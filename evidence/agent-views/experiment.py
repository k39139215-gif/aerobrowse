"""Run from the project root with the delegated Linux runner and a fresh output path."""

import base64
import gzip
import hashlib
import json
import sys
from importlib.metadata import version
from pathlib import Path
from typing import Any

import tiktoken

from aerobrowse import AeroBrowser
from aerobrowse.runtime import ResourceLimits
from aerobrowse.security import NetworkPolicy
from benchmarks.compatibility.fixtures import fixture_servers

BUDGET = 1024
SENTENCE = 'Ångström e\u0301 / नमस्ते مرحبا 中文 こんにちは 🌍 👩🏾‍🔬 "quoted" &amp; &lt;|endoftext|&gt;'
BODY = "".join(f"<p>{i} {SENTENCE}</p>" for i in range(300))
HTML = (
    "<title>Catalogue</title><main>"
    "<button onclick=\"document.querySelector('output').textContent='完了'\">Update</button>"
    "<output>Draft</output>"
    + BODY
    + "".join(f'<button name="sku-{i}">Repeat</button>' for i in range(79))
    + "<div hidden><button>WITHHELD</button></div></main>"
)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def independent_encoder():
    # Decode the checked vocabulary outside the product and its tokenizer cache.
    root = Path("aerobrowse/token_data")
    spec = json.loads((root / "manifest.json").read_bytes())["cl100k_base"]
    raw = gzip.decompress((root / "cl100k_base.tiktoken.gz").read_bytes())
    assert sha(raw) == spec["raw_sha256"]
    ranks = {}
    for line in raw.splitlines():
        key, rank = line.split()
        ranks[base64.b64decode(key, validate=True)] = int(rank)
    assert len(ranks) == spec["tokens"]
    return tiktoken.Encoding(
        name="audit-cl100k",
        pat_str=spec["pat_str"],
        mergeable_ranks=ranks,
        special_tokens=spec["special_tokens"],
    )


def canonical(value):
    return json.dumps(
        value,
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
        allow_nan=False,
    )


def stable(actions):
    return [{k: v for k, v in action.items() if k != "id"} for action in actions]


def exercise(engine, url, encoder, stream):
    def audit(kind, page):
        stream.write(canonical({"mode": engine, "kind": kind, "page": page}) + "\n")
        assert page["success"], page.get("error")
        assert page["session_id"] and page["request_id"]
        raw = canonical({k: v for k, v in page.items() if k != "serialized_output"})
        assert "WITHHELD" not in raw
        tokens = len(encoder.encode_ordinary(raw))
        assert tokens == page["serialized_output"]["tokens"]
        assert len(raw.encode()) == page["serialized_output"]["bytes"]
        if kind in ("paged", "diff"):
            assert page["content_trust"] == "untrusted_page_data" and tokens <= BUDGET
        return tokens

    with AeroBrowser(
        engine,
        policy=NetworkPolicy(allow_networks=("127.0.0.1/32",)),
        resource_limits=ResourceLimits(processes=256),
    ) as browser:
        full = browser.fetch(url)
        report = {"full_tokens": audit("full", full)}
        compact = browser.snapshot(compact=True)
        report["compact_tokens"] = audit("compact", compact)
        assert full["engine"] == compact["engine"] == engine
        page = browser.snapshot(max_tokens=BUDGET)
        first = page
        actions: list[dict[str, Any]] = []
        text = ""
        counts: list[int] = []
        while True:
            counts.append(audit("paged", page))
            assert page["snapshot_id"] == first["snapshot_id"]
            assert page.get("generation") == first.get("generation")
            assert (page["markdown_offset"], page["action_offset"]) == (
                len(text),
                len(actions),
            )
            text += page["markdown"]
            actions.extend(page["actions"])
            if not page["next_cursor"]:
                break
            assert len(counts) < 256 and (page["actions"] or page["markdown"])
            page = browser.snapshot(max_tokens=BUDGET, cursor=page["next_cursor"])
        assert len(counts) > 1 and text == full["markdown"] == compact["markdown"]
        assert (
            len(actions)
            == len(full["actions"])
            == len({a["id"] for a in actions})
            == 80
        )
        assert stable(actions) == stable(compact["actions"])
        assert [a["name"] for a in actions[1:]] == [f"sku-{i}" for i in range(79)]
        for projected, source in zip(actions, full["actions"], strict=True):
            assert all(v == source[k] for k, v in projected.items() if k != "id")
        report.update(
            page_tokens=counts,
            paged_total=sum(counts),
            characters=len(text),
            full_markdown_sha256=sha(full["markdown"].encode()),
            joined_markdown_sha256=sha(text.encode()),
            unique_actions=len(actions),
            ordered_actions_sha256=sha(canonical(stable(actions)).encode()),
        )
        if engine == "fidelity":
            changed = browser.click(actions[0]["id"], first["generation"])
            report["click_tokens"] = audit("click", changed)
        else:
            changed = full
        diff = browser.snapshot(max_tokens=BUDGET, since=first["snapshot_id"])
        report["diff_tokens"] = audit("diff", diff)
        assert diff["changed"] == (engine == "fidelity")
        span = diff["changes"]["markdown"]
        start = span["start"]
        assert not diff["next_cursor"] and not diff["actions"]
        assert len(diff["markdown"]) == span["inserted"]
        assert (
            text[:start] + diff["markdown"] + text[start + span["removed"] :]
            == changed["markdown"]
        )
        report["diff_span"] = span
        return report


def main():
    out = Path(sys.argv[1])
    out.mkdir()
    encoder = independent_encoder()
    report = {
        "tiktoken": version("tiktoken"),
        "budget": BUDGET,
        "html_sha256": sha(HTML.encode()),
    }
    with (
        fixture_servers({"/catalogue": HTML}) as origin,
        gzip.open(out / "pages.jsonl.gz", "xt", encoding="utf-8") as stream,
    ):
        for engine in ("turbo", "fidelity"):
            report[engine] = exercise(engine, origin + "/catalogue", encoder, stream)
    (out / "tokens.json").write_text(json.dumps(report, indent=2) + "\n")
    print(report)


if __name__ == "__main__":
    main()
