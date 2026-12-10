"""Run identical synthetic pages through Turbo and Fidelity and save raw receipts."""

from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread

from aerobrowse.benchmark import run, write_receipt
from aerobrowse.pruner import SemanticPruner

CASES = {
    "documentation": (
        '<nav><a href="/guide">Guide</a></nav>'
        "<main><h1>API reference</h1><pre>fetch(url)</pre>"
        "<p>Returns a structured snapshot.</p></main>"
    ),
    "ecommerce": (
        "<h1>Catalog</h1><article><h2>Keyboard</h2><p>₹2500</p>"
        "<button>Add to basket</button>"
        '<img src="/keyboard.png" alt="Mechanical keyboard"></article>'
    ),
    "news": (
        "<article><h1>Local council approves park</h1>"
        "<p>Reporter: Asha</p><p>The council voted on Monday.</p></article>"
    ),
    "dashboard": (
        '<main><h1>Receivables</h1><dl><dt>Open</dt><dd>₹42</dd></dl>'
        '<button aria-label="Refresh">↻</button></main>'
    ),
    "search": (
        '<main><h1>Results</h1><ol><li>'
        '<a href="https://example.com/one">First result</a>'
        "<p>Relevant snippet</p></li></ol></main>"
    ),
    "long_article": (
        "<article><h1>Long article</h1>"
        + "".join(
            f"<p>Section {i} discusses multilingual 中文 العربية content.</p>"
            for i in range(100)
        )
        + "</article>"
    ),
    "complex_table": (
        "<table><caption>Balances</caption>"
        '<tr><th id="name" scope="col">Name</th><th id="total">Total</th></tr>'
        '<tr><td headers="name">Alpha<table><tr><td>Nested</td></tr></table></td>'
        '<td headers="total">₹42</td></tr></table>'
    ),
    "form": (
        '<form><label for="n">Name</label><input id="n">'
        "<label>Choice<select><option>A</option></select></label>"
        '<label><input type="checkbox">Agree</label><button>Submit</button></form>'
    ),
}

EXPECTED = {
    "documentation": ("API reference", "fetch(url)", "structured snapshot"),
    "ecommerce": ("Catalog", "Keyboard", "₹2500", "Mechanical keyboard"),
    "news": ("Local council approves park", "Asha", "Monday"),
    "dashboard": ("Receivables", "Open", "₹42"),
    "search": ("Results", "First result", "Relevant snippet"),
    "long_article": (
        "Long article",
        "Section 0",
        "Section 99",
        "中文",
        "العربية",
    ),
    "complex_table": ("Balances", "Alpha", "Nested", "₹42"),
    "form": ("Name", "Choice", "Agree", "Submit"),
}


def main() -> None:
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            name = self.path.strip("/").split("?", 1)[0] or "documentation"
            if name not in CASES:
                self.send_error(404)
                return
            body = (
                '<!doctype html><html><head><meta charset="utf-8">'
                f"<title>{name}</title></head><body>{CASES[name]}</body></html>"
            ).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_args):
            return

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        base_url = f"http://127.0.0.1:{server.server_port}"
        suite = {
            "schema_version": 1,
            "created_at": datetime.now(UTC).isoformat(),
            "fixture_source": "benchmarks.controlled.CASES",
            "methodology": {
                "repeats_per_engine_per_fixture": 5,
                "concurrency": 2,
                "engines": ["turbo", "fidelity"],
                "network": "loopback-only explicit allowlist",
                "limitations": [
                    "Synthetic HTML fixtures are not production-site compatibility tests",
                    "Fidelity is expected to fail closed on hosts without Linux namespace support",
                    "RSS is sampled process-tree RSS, not an exact peak",
                    "Concurrent load exercises Turbo SDK sessions, not a multi-tenant MCP deployment",
                ],
            },
            "fixtures": {},
        }
        for name in CASES:
            suite["fixtures"][name] = run(
                f"{base_url}/{name}",
                repeats=5,
                concurrency=2,
                allow_networks=("127.0.0.1/32",),
            )
    finally:
        server.shutdown()
        server.server_close()
        thread.join()

    suite["extraction_contracts"] = []
    for name, html in CASES.items():
        value = SemanticPruner().prune(html, base_url="https://fixture.invalid")
        markdown = value["markdown"]
        suite["extraction_contracts"].append(
            {
                "fixture": name,
                "required_markers": list(EXPECTED[name]),
                "retained_markers": [
                    marker for marker in EXPECTED[name] if marker in markdown
                ],
                "marker_recall": round(
                    sum(marker in markdown for marker in EXPECTED[name])
                    / len(EXPECTED[name]),
                    4,
                ),
                "original_tokens": value["original_tokens"],
                "extracted_tokens": value["extracted_tokens"],
                "token_reduction_pct": value["token_reduction_pct"],
                "tokenizer": value["tokenizer"],
                "quality": value["quality"],
                "note": (
                    "Marker recall is a deterministic fixture assertion, "
                    "not semantic production recall."
                ),
            }
        )

    destination = write_receipt(
        "evidence/controlled-suite-"
        f"{datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ')}.json",
        suite,
    )
    print(destination)


if __name__ == "__main__":
    main()
