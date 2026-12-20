"""Owned-fixture QuickJS embedding with a bounded, policy-bound host bridge."""

import ctypes
import json
import logging
import time
from pathlib import Path
from urllib.parse import urljoin, urlsplit

from aerobrowse.pruner import SemanticPruner
from aerobrowse.security import NetworkPolicy, SafeTransport
from aerobrowse.tokens import measure_output
from experiments.engine_spike.arena import Arena

HERE = Path(__file__).resolve().parent
LIBRARY = Path("/var/tmp/aero-engine-spike-20261216/libaeroquickjs.so")
CALL = ctypes.CFUNCTYPE(ctypes.c_void_p, ctypes.c_char_p)
LOGGER = logging.getLogger(__name__)


class Runtime:
    def __init__(self, source, url, transport=None):
        self.transport = transport or SafeTransport(NetworkPolicy())
        self.owns_transport = transport is None
        self.lib = ctypes.CDLL(str(LIBRARY))
        self.lib.ab_create.argtypes = [CALL]
        self.lib.ab_create.restype = ctypes.c_void_p
        self.lib.ab_eval.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_char_p]
        self.lib.ab_eval.restype = ctypes.c_void_p
        self.lib.ab_jobs.argtypes = [ctypes.c_void_p]
        self.lib.ab_jobs.restype = ctypes.c_void_p
        self.lib.ab_release.argtypes = [ctypes.c_void_p]
        self.lib.ab_close.argtypes = [ctypes.c_void_p]
        self._reply = None
        self._callback = CALL(self._bridge)
        self.pointer = self.lib.ab_create(self._callback)
        if not self.pointer:
            raise RuntimeError("QuickJS runtime allocation failed")
        self.errors = []
        try:
            self.execute(
                "globalThis.__initialNodes="
                + json.dumps(Arena.parse(source).nodes)
                + ";globalThis.__initialURL="
                + json.dumps(url)
                + ";",
                "initial-document",
            )
            self.execute((HERE / "dom.js").read_text(), "owned-dom-facade")
        except BaseException:
            self.close()
            raise

    def _bridge(self, raw):
        try:
            request = json.loads(raw)
            operation = request["op"]
            if operation == "parse":
                result = Arena.parse(request["value"]).nodes
            elif operation == "serialize":
                tree = Arena()
                tree.nodes = request["nodes"]
                result = "".join(
                    tree.serialize(c) for c in tree.nodes[request["id"]]["children"]
                )
            elif operation == "url":
                joined = urljoin(request["base"], request["value"])
                parts = urlsplit(joined)
                result = {
                    "href": joined,
                    "origin": parts.scheme + "://" + parts.netloc,
                    "protocol": parts.scheme + ":",
                    "host": parts.netloc,
                    "hostname": parts.hostname,
                    "pathname": parts.path,
                    "hash": "#" + parts.fragment if parts.fragment else "",
                    "search": "?" + parts.query if parts.query else "",
                }
            elif operation == "monotonic":
                result = time.monotonic_ns() / 1_000_000
            elif operation == "fetch":
                response = self.transport.request(
                    urljoin(request["base"], request["value"]),
                    method=request.get("method", "GET"),
                    body=request.get("body", "").encode(),
                )
                result = {
                    "body": response.body.decode("utf-8", errors="replace"),
                    "status": response.status,
                    "url": response.url,
                    "headers": response.headers,
                }
            else:
                raise ValueError("Unsupported host operation")
        except Exception as exc:
            LOGGER.exception("Experimental host bridge rejected a request")
            result = {
                "host_error": getattr(exc, "code", type(exc).__name__) + " " + str(exc)
            }
        self._reply = ctypes.create_string_buffer(
            json.dumps(result, ensure_ascii=False).encode()
        )
        return ctypes.addressof(self._reply)

    def _string(self, pointer):
        if not pointer:
            raise RuntimeError("QuickJS returned no string")
        try:
            text = ctypes.string_at(pointer).decode("utf-8", errors="replace")
        finally:
            self.lib.ab_release(pointer)
        if text.startswith("ERR:"):
            raise RuntimeError(text[4:])
        return text

    def execute(self, source, filename="owned-script"):
        return self._string(
            self.lib.ab_eval(self.pointer, source.encode(), filename.encode())
        )

    def drain(self):
        deadline = time.monotonic() + 3
        for _ in range(1000):
            self._string(self.lib.ab_jobs(self.pointer))
            tasks = json.loads(self.execute("JSON.stringify(__tick())"))
            self._string(self.lib.ab_jobs(self.pointer))
            if not tasks["pending"]:
                return
            if time.monotonic() >= deadline:
                raise RuntimeError("Event loop deadline exceeded")
            time.sleep(min(max(tasks["delay"] / 1000, 0.001), 0.05))
        raise RuntimeError("Event loop task limit exceeded")

    def serialize(self):
        arena = Arena()
        arena.nodes = json.loads(self.execute("JSON.stringify(__dump())"))
        return arena.serialize()

    def diagnostics(self):
        return json.loads(self.execute("JSON.stringify(__diagnostics())")) + self.errors

    def close(self):
        if self.pointer:
            self.lib.ab_close(self.pointer)
            self.pointer = None
        if self.owns_transport:
            self.transport.close()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()


class ExperimentalBrowser:
    def __init__(self, policy=None):
        self.policy = policy or NetworkPolicy()
        self.transport = SafeTransport(self.policy)
        self.runtime = None
        self.url = None
        self.network = []

    def fetch(self, url):
        if self.runtime:
            self.runtime.close()
        response = self.transport.request(url)
        self.network.append(
            {"url": response.url, "status": response.status, "kind": "navigation"}
        )
        self.url = response.url
        source = response.body.decode("utf-8", errors="replace")
        initial = Arena.parse(source)
        self.runtime = Runtime(source, response.url, self.transport)
        for node in initial.nodes:
            if node["tag"] != "script":
                continue
            filename = "inline-script"
            if node["attrs"].get("type", "") not in (
                "",
                "text/javascript",
                "application/javascript",
            ):
                self.runtime.errors.append(
                    {"kind": "unsupported_script_type", "type": node["attrs"]["type"]}
                )
                continue
            try:
                if node["attrs"].get("src"):
                    resource = self.transport.request(
                        urljoin(response.url, node["attrs"]["src"])
                    )
                    self.network.append(
                        {
                            "url": resource.url,
                            "status": resource.status,
                            "kind": "script",
                        }
                    )
                    script = resource.body.decode("utf-8", errors="replace")
                    filename = resource.url
                else:
                    script = "".join(initial.nodes[c]["text"] for c in node["children"])
                self.runtime.execute(script, filename)
                self.runtime.drain()
            except RuntimeError as exc:
                self.runtime.errors.append(
                    {
                        "kind": "script_exception",
                        "script": filename,
                        "message": str(exc),
                    }
                )
        try:
            self.runtime.execute("__ready()")
            self.runtime.drain()
        except RuntimeError as exc:
            self.runtime.errors.append(
                {"kind": "event_loop_exception", "message": str(exc)}
            )
        return self.snapshot()

    def snapshot(self):
        self.url = json.loads(self.runtime.execute("JSON.stringify(location.href)"))
        result = SemanticPruner().prune(self.runtime.serialize(), self.url)
        result.update(
            success=not self.runtime.errors,
            url=self.url,
            engine="experimental-quickjs",
            diagnostics=self.runtime.diagnostics(),
        )
        result.update(measure_output(result))
        return result

    def click(self, label):
        self.runtime.execute("__clickLabel(" + json.dumps(label) + ")")
        self.runtime.drain()
        return self.snapshot()

    def close(self):
        if self.runtime:
            self.runtime.close()
            self.runtime = None
        self.transport.close()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()
