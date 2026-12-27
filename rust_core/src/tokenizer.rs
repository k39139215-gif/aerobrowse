//! The standalone CLI can count short inputs without initializing the full encoder.
mod indexed;

use std::sync::{Once, OnceLock};
use tiktoken_rs::CoreBPE;

struct Tokenizer {
    value: OnceLock<Result<CoreBPE, String>>,
    warming: Once,
    initialize: fn() -> Result<CoreBPE, String>,
}

impl Tokenizer {
    const fn new(initialize: fn() -> Result<CoreBPE, String>) -> Self {
        Self {
            value: OnceLock::new(),
            warming: Once::new(),
            initialize,
        }
    }

    fn get(&self) -> Result<&CoreBPE, String> {
        self.value
            .get_or_init(|| {
                std::panic::catch_unwind(self.initialize)
                    .unwrap_or_else(|_| Err("TOKENIZER_ERROR".into()))
            })
            .as_ref()
            .map_err(|_| "TOKENIZER_ERROR".into())
    }

    fn prewarm(&'static self) {
        self.warming.call_once(|| {
            // Dropping the handle detaches this bounded, process-local work.
            // If spawning fails, real use still initializes synchronously.
            let _ = std::thread::Builder::new()
                .name("aero-tokenizer".into())
                .spawn(move || {
                    let _ = self.get();
                });
        });
    }
}

static TOKENIZER: Tokenizer =
    Tokenizer::new(|| tiktoken_rs::cl100k_base().map_err(|_| "TOKENIZER_ERROR".into()));

pub(crate) enum TokenCounter {
    Full,
    Indexed(indexed::Session),
}

impl TokenCounter {
    pub(crate) fn indexed() -> Self {
        Self::Indexed(indexed::Session::default())
    }

    pub(crate) fn counts(&self, html: &str, markdown: &str) -> Result<(usize, usize), String> {
        self.counts_with(html, markdown, &TOKENIZER)
    }

    fn counts_with(
        &self,
        html: &str,
        markdown: &str,
        full: &Tokenizer,
    ) -> Result<(usize, usize), String> {
        let reduced = match self {
            Self::Indexed(session) => session.encoder(html, markdown),
            Self::Full => None,
        };
        let enc = match reduced.as_deref() {
            Some(enc) => enc,
            None => full.get()?,
        };
        Ok((
            enc.encode_ordinary(html).len(),
            enc.encode_ordinary(markdown).len(),
        ))
    }
}

pub fn prewarm() {
    TOKENIZER.prewarm();
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::sync::atomic::{AtomicUsize, Ordering};
    use std::sync::mpsc::{sync_channel, SyncSender};
    use std::time::Duration;

    #[test]
    fn prewarm_begins_before_real_use_and_retains_the_exact_failure() {
        static SIGNAL: OnceLock<SyncSender<()>> = OnceLock::new();
        static ATTEMPTS: AtomicUsize = AtomicUsize::new(0);
        static TEST: Tokenizer = Tokenizer::new(|| {
            ATTEMPTS.fetch_add(1, Ordering::SeqCst);
            SIGNAL.get().unwrap().send(()).unwrap();
            Err("broken vocabulary".into())
        });
        let (send, receive) = sync_channel(1);
        SIGNAL.set(send).unwrap();
        TEST.prewarm();
        receive
            .recv_timeout(Duration::from_secs(3))
            .expect("initialization must start before extraction");
        for _ in 0..3 {
            TEST.prewarm();
            assert_eq!(TEST.get().err().as_deref(), Some("TOKENIZER_ERROR"));
        }
        assert_eq!(ATTEMPTS.load(Ordering::SeqCst), 1);
    }

    #[test]
    fn initializer_panic_is_a_tokenizer_error_on_every_real_use() {
        static ATTEMPTS: AtomicUsize = AtomicUsize::new(0);
        static TEST: Tokenizer = Tokenizer::new(|| {
            ATTEMPTS.fetch_add(1, Ordering::SeqCst);
            panic!("initializer failure")
        });
        for _ in 0..3 {
            assert_eq!(TEST.get().err().as_deref(), Some("TOKENIZER_ERROR"));
        }
        assert_eq!(ATTEMPTS.load(Ordering::SeqCst), 1);
    }
}
