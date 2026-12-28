"""Owned-fixture QuickJS embedding with a bounded, policy-bound host bridge."""

import ctypes
import json
import logging
import os
import time
from pathlib import Path
from urllib.parse import urljoin, urlsplit

from aerobrowse.pruner import SemanticPruner
from aerobrowse.security import NetworkPolicy, SafeTransport
from aerobrowse.tokens import measure_output
from experiments.engine_spike.arena import Arena

HERE = Path(__file__).resolve().parent
LIBRARY = Path(
    os.environ.get(
        "AEROBROWSE_SPIKE_LIBRARY",
        "/var/tmp/aero-engine-spike-20261216/libaeroquickjs.so",
    )
)
CALL = ctypes.CFUNCTYPE(ctypes.c_void_p, ctypes.c_char_p)
LOGGER = logging.getLogger(__name__)


class Runtime:
    def __init__(self, source, url, transport=None, frame_documents=None):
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
                + ";globalThis.__initialFrames="
                + json.dumps(frame_documents or {})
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
        source = json.loads(self.execute("JSON.stringify(__dump())"))
        arena = Arena()

        def add(source_id, parent_id):
            node = source[source_id]
            accessible_frame = (
                node["tag"] == "iframe" and node.get("frame_document") is not None
            )
            identity = len(arena.nodes)
            arena.nodes.append(
                {
                    "tag": "div" if accessible_frame else node["tag"],
                    "attrs": ({} if accessible_frame else dict(node.get("attrs", {}))),
                    "text": node.get("text", ""),
                    "children": [],
                    "parent": parent_id,
                }
            )
            arena.nodes[parent_id]["children"].append(identity)
            if accessible_frame:
                document_id = node["frame_document"]
                for child_id in source[document_id]["children"]:
                    add(child_id, identity)
                return
            shadow_id = node.get("shadow_root")
            if shadow_id is None:
                for child_id in node.get("children", []):
                    add(child_id, identity)
                return

            light_children = node.get("children", [])
            shadow_children = source[shadow_id]["children"]
            for child_id in shadow_children:
                child = source[child_id]
                if child["tag"] != "slot":
                    add(child_id, identity)
                    continue
                slot_name = child.get("attrs", {}).get("name", "")
                assigned = [
                    light_id
                    for light_id in light_children
                    if source[light_id].get("attrs", {}).get("slot", "") == slot_name
                ]
                for assigned_id in assigned or child.get("children", []):
                    add(assigned_id, identity)

        for child_id in source[0]["children"]:
            add(child_id, 0)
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
        self._initial_node_count = len(initial.nodes)
        frame_documents = {}
        parent = urlsplit(response.url)
        parent_origin = (
            parent.scheme.lower(),
            (parent.hostname or "").lower(),
            parent.port or (443 if parent.scheme == "https" else 80),
        )
        for identity, node in enumerate(initial.nodes):
            if node["tag"] != "iframe":
                continue
            srcdoc = node["attrs"].get("srcdoc")
            frame_url = response.url
            frame_html = srcdoc
            accessible = True
            if srcdoc is None and node["attrs"].get("src"):
                target = urljoin(response.url, node["attrs"]["src"])
                parts = urlsplit(target)
                target_origin = (
                    parts.scheme.lower(),
                    (parts.hostname or "").lower(),
                    parts.port or (443 if parts.scheme == "https" else 80),
                )
                accessible = target_origin == parent_origin
                if accessible:
                    frame_response = self.transport.request(target)
                    frame_url = frame_response.url
                    final = urlsplit(frame_url)
                    final_origin = (
                        final.scheme.lower(),
                        (final.hostname or "").lower(),
                        final.port or (443 if final.scheme == "https" else 80),
                    )
                    accessible = final_origin == parent_origin
                    if accessible:
                        frame_html = frame_response.body.decode(
                            "utf-8", errors="replace"
                        )
                        self.network.append(
                            {
                                "url": frame_response.url,
                                "status": frame_response.status,
                                "kind": "iframe",
                            }
                        )
            frame_documents[str(identity)] = {
                "accessible": accessible,
                "url": frame_url,
                "html": frame_html if accessible else None,
            }
        self.runtime = Runtime(source, response.url, self.transport, frame_documents)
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
        self._load_dynamic_frames()
        return self.snapshot()

    @staticmethod
    def _origin(url):
        parts = urlsplit(url)
        return (
            parts.scheme.lower(),
            (parts.hostname or "").lower(),
            parts.port or (443 if parts.scheme.lower() == "https" else 80),
        )

    def _load_dynamic_frames(self):
        frames = json.loads(
            self.runtime.execute(
                "JSON.stringify(__dump().map((node,id)=>node.tag==='iframe'?"
                "{id,src:node.attrs.src||'',srcdoc:node.attrs.srcdoc||''}:null).filter(Boolean))"
            )
        )
        parent_origin = self._origin(self.url)
        for frame in frames:
            identity = frame["id"]
            if frame["id"] < self._initial_node_count:
                continue
            accessible, frame_url, frame_html = True, self.url, frame["srcdoc"] or None
            if not frame_html and frame["src"]:
                target = urljoin(self.url, frame["src"])
                if self._origin(target) != parent_origin:
                    accessible = False
                else:
                    response = self.transport.request(target)
                    frame_url = response.url
                    accessible = self._origin(frame_url) == parent_origin
                    if accessible:
                        frame_html = response.body.decode("utf-8", errors="replace")
                        self.network.append(
                            {
                                "url": response.url,
                                "status": response.status,
                                "kind": "iframe",
                            }
                        )
            details = {
                "accessible": accessible,
                "url": frame_url
                if accessible
                else target
                if frame["src"]
                else self.url,
                "html": frame_html if accessible else None,
            }
            self.runtime.execute(
                "__installFrame(" + str(identity) + "," + json.dumps(details) + ")"
            )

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
