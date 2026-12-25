"""Replay every scored response and publish per-document comparisons."""

import argparse
import gzip
import json
from collections import Counter
from pathlib import Path
from statistics import median

from benchmarks.compatibility.fixtures import HELD_OUT, cases
from benchmarks.head_to_head.scoring import compare, evaluate, summarize

ENGINES = "SBDJ"
QUALITY = ("Strings", "Exclusions", "Actions", "Cells")
RESOURCES = ("Cold ms", "Warm ms", "Peak PSS MiB", "Processes")


def quality(m):
    if not m:
        return (None,) * 5
    return (
        m["found_strings"],
        m["prohibited_strings"] - len(m["leaked_strings"]),
        m["correct_actions"] if m["expected_actions"] else None,
        sum(c["matched"] for c in m["table_cells"]) if m["table_cells"] else None,
        m["actual_actions"],
    )


def outcomes(a, b):
    counts = Counter(
        "?" if x is None or y is None else "W" if x > y else "L" if x < y else "T"
        for x, y in zip(a, b, strict=True)
    )
    if counts["?"] == len(a):
        return "–"
    return "/".join(str(counts[k]) for k in "WLT?")


def resources(row):
    m = row["memory"]
    return (
        row["cold_ms"],
        row["warm_ms"],
        m["peak"]["pss_bytes"] / 2**20 if m["valid"] else None,
        m["processes"] or None,
    )


def replay(path, fixtures, engines=ENGINES):
    rows = {}
    sequence: list[tuple[int, str, str]] = []
    for r in range(3):
        for j, case in enumerate(fixtures):
            offset = (r + j) % len(engines)
            sequence.extend(
                (r + 1, case["id"], e) for e in engines[offset:] + engines[:offset]
            )
    with gzip.open(path, "rt") if path.suffix == ".gz" else path.open() as stream:
        for line, expected in zip(stream, sequence, strict=True):
            row = json.loads(line)
            key = row["round"], row["id"], row["engine"]
            if key != expected or row["survivors"] or row["wrapper_cgroup_left"]:
                raise ValueError(f"Check ordering or cleanup at {key}")
            case = next(c for c in fixtures if c["id"] == row["id"])
            times = []
            for req in row["requests"]:
                score = evaluate(case, row["base"], key[2], req["raw"])
                if json.loads(json.dumps(score)) != req["metrics"] or req["ms"] <= 0:
                    raise ValueError(f"Check response at {key}")
                times.append(req["ms"] if score else None)
            if summarize(times or [None]) != (row["cold_ms"], row["warm_ms"]):
                raise ValueError(f"Check times at {key}")
            m = row["memory"]
            if m["valid"]:
                p = m["peak"]
                if not (
                    p["complete"]
                    and not p["errors"]
                    and 0 < p["processes"] == len(p["members"]) <= m["processes"]
                    and sum(x["pss_bytes"] for x in p["members"]) == p["pss_bytes"] > 0
                ):
                    raise ValueError(f"Check peak at {key}")
            rows[key] = row
    return rows


def table(lines, columns):
    lines.extend(["", "| " + " | ".join(columns) + " |", "|" + " --- |" * len(columns)])


def add(lines, *values):
    lines.append("| " + " | ".join(map(str, values)) + " |")


def display(value):
    if value is None:
        return "–"
    return str(value) if isinstance(value, int) else f"{value:.3f}"


def distribution(values):
    detail = " / ".join(map(display, values))
    middle = display(median(values)) if None not in values else "–"
    return f"**{middle}** ({detail})"


def frequencies(scores, expected):
    if not expected:
        return "–"
    return ", ".join(
        f"{x}/{expected} ×{n}" if x is not None else f"unavailable ×{n}"
        for x, n in Counter(scores).items()
    )


def scores_for(row):
    return [quality(x["metrics"]) for x in row["requests"]] + [(None,) * 5] * (
        21 - len(row["requests"])
    )


def report(rows, fixtures, engines=ENGINES):
    lines = [
        "# All four configurations by fixture",
        "",
        "S = AeroBrowse static, B = AeroBrowse browser, D = Obscura default, J = Obscura networkidle0. The held-out fixtures are article-ad, light-ui and long-report. A dash indicates no expectation or no usable observation. See [the protocol](CRITERIA.md) for exact definitions.",
    ]
    if "R" in engines:
        lines = [
            "# Standalone Rust CLI and Obscura default by fixture",
            "",
            (
                "R = AeroBrowse turbo-session, D = Obscura 0.2.9 default. "
                "The held-out fixtures are article-ad, light-ui and long-report. "
                "A dash indicates no expectation or no usable observation."
            ),
        ]
    groups = {
        c["id"]: {e: [rows[r, c["id"], e] for r in (1, 2, 3)] for e in engines}
        for c in fixtures
    }
    scores = {
        (name, e): [s for r in group[e] for s in scores_for(r)]
        for name, group in groups.items()
        for e in engines
    }
    for i, field in enumerate(
        ("must_appear", "must_not_appear", "actions", "table_cells")
    ):
        lines.extend(
            [
                "",
                f"## {QUALITY[i]}",
                "",
                "Each entry gives matches/expected × number of responses across 63 attempts. The round detail below separates the cold result from the 20 warm calls and includes actual action counts.",
            ]
        )
        table(lines, ["Fixture", *engines])
        for c in fixtures:
            n = len(c.get(field, []))
            if n:
                add(
                    lines,
                    c["id"],
                    *(
                        frequencies([s[i] for s in scores[c["id"], e]], n)
                        for e in engines
                    ),
                )
    for i, label in enumerate(RESOURCES):
        lines.extend(
            [
                "",
                f"## {label}",
                "",
                "Median in bold, then rounds 1 / 2 / 3. Warm entries are medians of 20. Process count is the largest observed, including the parent.",
            ]
        )
        table(lines, ["Fixture", *engines])
        for name, g in groups.items():
            add(
                lines,
                name,
                *(distribution([resources(r)[i] for r in g[e]]) for e in engines),
            )
    lines.extend(
        [
            "",
            "## All pairwise comparisons",
            "",
            "Quality cells give AeroBrowse win/loss/tie/unavailable counts, pairing requests by round and index. Resource cells classify three-round medians using the registered range rule. For gaps within noise the arrow shows the raw direction for AeroBrowse (↓ lower cost, ↑ higher cost). A tie indicates equal medians. Exact values are in the raw stream.",
        ]
    )
    for a in (e for e in engines if e in "SBR"):
        for b in (e for e in engines if e in "DJ"):
            lines.extend(["", f"### {a} vs {b}"])
            table(lines, ["Fixture", *QUALITY, *RESOURCES])
            for name, g in groups.items():
                q = [
                    outcomes(
                        [v[i] for v in scores[name, a]], [v[i] for v in scores[name, b]]
                    )
                    for i in range(4)
                ]
                costs = []
                for i in range(4):
                    x, y = ([resources(r)[i] for r in g[e]] for e in (a, b))
                    verdict = compare(x, y)
                    if verdict == "noise":
                        verdict += " ↑" if median(x) > median(y) else " ↓"
                    costs.append(verdict)
                add(lines, name, *q, *costs)
    lines.extend(
        [
            "",
            "## Round detail",
            "",
            "Each tuple gives required strings found, prohibited strings excluded, correct actions, matching cells and actual actions, in that order. Warm counts follow ×. Errors include missing requests. Processes are shown at peak PSS and at the observed maximum. Read races are included in the incomplete column.",
        ]
    )

    def vector(v):
        return " · ".join(map(display, v))

    for r in (1, 2, 3):
        lines.extend(["", f"### Round {r}"])
        table(
            lines,
            [
                "Fixture",
                "Mode",
                "Cold",
                "Warm",
                "Errors",
                "Peak / max processes",
                "Incomplete / samples",
            ],
        )
        for name, g in groups.items():
            for e in engines:
                row = g[e][r - 1]
                first, *rest = scores_for(row)
                warm = ", ".join(f"{vector(k)} ×{n}" for k, n in Counter(rest).items())
                m = row["memory"]
                peak = m["peak"]["processes"] if m["valid"] else "–"
                add(
                    lines,
                    name,
                    e,
                    vector(first),
                    warm,
                    21 - sum(bool(x["metrics"]) for x in row["requests"]),
                    f"{peak} / {m['processes']}",
                    f"{m['incomplete']} / {m['samples']}",
                )
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("data", type=Path)
    parser.add_argument("matrix", type=Path)
    parser.add_argument("--engines", choices=(ENGINES, "RD", "DR"), default=ENGINES)
    args = parser.parse_args()
    fixtures = cases() + json.loads(HELD_OUT.read_bytes())
    rows = replay(args.data, fixtures, args.engines)
    with args.matrix.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(report(rows, fixtures, args.engines))


if __name__ == "__main__":
    main()
