//! Run one script in a fresh VM. No Rust function, module loader or OS object
//! is installed in the global object. Only the parent can grant a GET.
use super::{mount::MAX_SCRIPT, Event, Job, FRAME, MAX_FETCH, MAX_WRITE, WORKER};
use rquickjs::{context::intrinsic, promise::PromiseHookType, Context, Function, Module, Runtime};
use std::cell::Cell;
use std::io::{self, BufRead, Read, Write};
use std::process::ExitCode;
use std::rc::Rc;
use std::time::{Duration, Instant};

const JS_TIME: Duration = Duration::from_millis(50);

pub(super) fn evaluate(job: &Job, mut get: impl FnMut(String) -> Option<String>) -> Option<Event> {
    if job.source.len() > MAX_SCRIPT || !matches!(job.id.as_str(), "app" | "root" | "__next") {
        return None;
    }
    let rt = Runtime::new().ok()?;
    rt.set_memory_limit(8 * 1024 * 1024);
    rt.set_max_stack_size(256 * 1024);
    let deadline = Rc::new(Cell::new(Instant::now() + JS_TIME));
    let limit = deadline.clone();
    rt.set_interrupt_handler(Some(Box::new(move || Instant::now() >= limit.get())));
    let rejected = Rc::new(Cell::new(false));
    let failed = rejected.clone();
    rt.set_host_promise_rejection_tracker(Some(Box::new(move |_, _, _, handled| {
        if !handled {
            failed.set(true);
        }
    })));
    let pending = Rc::new(Cell::new(0i64));
    let count = pending.clone();
    rt.set_promise_hook(Some(Box::new(move |_, kind, _, _| match kind {
        PromiseHookType::Init => count.set(count.get() + 1),
        PromiseHookType::Resolve => count.set(count.get() - 1),
        _ => {}
    })));
    let context =
        Context::custom::<(intrinsic::Eval, intrinsic::Json, intrinsic::Promise)>(&rt).ok()?;
    context.with(|ctx| {
        let init = ctx.eval::<Function, _>(include_str!("runtime.js")).ok()?;
        let step: Function = init.call((job.id.as_str(),)).ok()?;
        let module = if job.module {
            Some(Module::evaluate(ctx.clone(), "inline.mjs", job.source.as_str()).ok()?)
        } else {
            ctx.eval::<(), _>(job.source.as_str()).ok()?;
            None
        };
        let mut reply = None;
        // Up to 16 callbacks, a fetch and its resolution, then the final write.
        for _ in 0..19 {
            ctx.drain_jobs().ok()?;
            if rejected.get() || Instant::now() >= deadline.get() {
                return None;
            }
            let result: Vec<String> = match reply.take() {
                Some(body) => step.call((body,)).ok()?,
                None => step.call(()).ok()?,
            };
            if Instant::now() >= deadline.get() || rejected.get() {
                return None;
            }
            let [action, value]: [String; 2] = result.try_into().ok()?;
            match action.as_str() {
                "again" => continue,
                "fetch" if value.len() <= 8192 => {
                    let start = Instant::now();
                    let body = get(value)?;
                    if body.len() > MAX_FETCH {
                        return None;
                    }
                    reply = Some(body);
                    // Only the parent wall timeout includes network wait time.
                    deadline.set(deadline.get() + start.elapsed());
                }
                "html" | "text" if value.len() <= MAX_WRITE && pending.get() == 0 => {
                    if let Some(module) = module {
                        module.result::<()>()?.ok()?;
                    }
                    return Some(if action == "html" {
                        Event::Html(value)
                    } else {
                        Event::Text(value)
                    });
                }
                _ => return None,
            }
        }
        None
    })
}

fn read<T: serde::de::DeserializeOwned>(input: &mut impl BufRead) -> Option<T> {
    let mut buf = Vec::new();
    input.take(FRAME as u64).read_until(b'\n', &mut buf).ok()?;
    if buf.last() != Some(&b'\n') {
        return None;
    }
    serde_json::from_slice(&buf).ok()
}

fn send(event: &Event) -> Option<()> {
    let mut out = io::stdout().lock();
    serde_json::to_writer(&mut out, event).ok()?;
    out.write_all(b"\n").ok()?;
    out.flush().ok()
}

pub fn run_worker() -> ExitCode {
    // Only the sandbox launcher uses this executable name. Normal CLI usage
    // must never accept arbitrary script input on its JSON session stream.
    if std::env::args_os().next().as_deref() != Some(std::ffi::OsStr::new(WORKER)) {
        return ExitCode::FAILURE;
    }
    let mut input = io::stdin().lock();
    let result = read(&mut input).and_then(|job| {
        evaluate(&job, |path| {
            send(&Event::Fetch(path))?;
            read(&mut input)
        })
    });
    if result.as_ref().and_then(send).is_some() {
        ExitCode::SUCCESS
    } else {
        ExitCode::FAILURE
    }
}
