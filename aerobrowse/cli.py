"""AeroBrowse CLI. MCP stdout is reserved exclusively for protocol messages."""

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any


def cmd_fetch(args: Any) -> None:
    from aerobrowse.errors import AeroError
    from aerobrowse.sdk import AeroBrowser

    try:
        if args.screenshot_dir is not None:
            result = AeroBrowser.screenshot_batch(
                args.url,
                args.screenshot_dir,
                concurrency=args.concurrency or 1,
                block_resources=args.block_resources,
                viewport=args.viewport,
                full_page=args.full_page,
            )
            print(json.dumps(result))
            return
        with AeroBrowser(default_mode="fidelity" if args.js else "auto") as browser:
            result = browser.fetch(
                args.url[0],
                force_fidelity=args.js,
                screenshot=args.screenshot,
                full_page=args.full_page,
                viewport=args.viewport,
            )
    except AeroError as exc:
        result = exc.result()
    print(json.dumps(result, ensure_ascii=False))
    if not result.get("success"):
        raise SystemExit(1)


def cmd_mcp(args: Any) -> None:
    if args.engine == "native":
        if sys.platform != "linux":
            raise SystemExit(
                "NATIVE_PLATFORM_UNAVAILABLE: native browser MCP requires Linux"
            )
        configured = args.native_binary or os.environ.get("AEROBROWSE_NATIVE_BINARY")
        if not configured:
            raise SystemExit(
                "NATIVE_BINARY_REQUIRED: set --native-binary or AEROBROWSE_NATIVE_BINARY"
            )
        try:
            binary = Path(configured).expanduser().resolve(strict=True)
            if not binary.is_file() or not os.access(binary, os.X_OK):
                raise OSError("not an executable file")
            # Replace this process so stdio, signals and exit status belong to Rust.
            os.execv(str(binary), [str(binary), "native-mcp"])
        except (OSError, RuntimeError, ValueError):
            raise SystemExit(
                "NATIVE_RUNTIME_UNAVAILABLE: native executable could not be launched"
            ) from None
        return

    from aerobrowse.mcp_server import run_mcp

    run_mcp()


def cmd_bench(args: Any) -> None:
    from aerobrowse.benchmark import run

    print(json.dumps(run(args.url), ensure_ascii=False, indent=2))


def _viewport(value: str) -> tuple[int, int]:
    width, _, height = value.lower().partition("x")
    if not (
        width.isascii()
        and height.isascii()
        and width.isdecimal()
        and height.isdecimal()
        and 1 <= int(width) <= 4096
        and 1 <= int(height) <= 4096
    ):
        raise argparse.ArgumentTypeError("expected WxH with dimensions 1 to 4096")
    return int(width), int(height)


def main() -> None:
    from aerobrowse.errors import AeroError
    from aerobrowse.screenshots import MAX_CONCURRENCY, parse_resources

    parser = argparse.ArgumentParser(
        description="Hybrid HTTP and isolated Chromium browsing"
    )
    sub = parser.add_subparsers(dest="command", required=True)
    fetch = sub.add_parser("fetch")
    fetch.add_argument("url", nargs="+")
    fetch.add_argument("--js", action="store_true")
    fetch.add_argument(
        "--markdown",
        "-m",
        action="store_true",
        help="Accepted for compatibility; JSON includes markdown",
    )
    fetch.add_argument(
        "--actions",
        "-a",
        action="store_true",
        help="Accepted for compatibility; JSON includes actions",
    )
    output = fetch.add_mutually_exclusive_group()
    output.add_argument(
        "--screenshot-dir",
        type=Path,
        help="Save numbered PNGs in fresh contexts using one browser",
    )
    output.add_argument(
        "--screenshot", metavar="OUTPUT.png", help="Capture in isolated Chromium"
    )
    fetch.add_argument(
        "-j",
        "--concurrency",
        type=int,
        choices=range(1, MAX_CONCURRENCY + 1),
        help="Maximum simultaneous screenshot contexts (default 1, requires --screenshot-dir)",
    )
    fetch.add_argument(
        "--block-resources",
        metavar="TYPES",
        help="Skip comma-separated media, font, image or tracker requests in screenshot batches (default off)",
    )
    fetch.add_argument(
        "--full-page", action="store_true", help="Include content below the fold"
    )
    fetch.add_argument(
        "--viewport",
        type=_viewport,
        metavar="WxH",
        help="Set Chromium viewport in CSS pixels",
    )
    fetch.set_defaults(func=cmd_fetch)
    mcp = sub.add_parser("mcp")
    mcp.add_argument(
        "--engine",
        choices=("python", "native"),
        default="python",
        help="MCP runtime; native uses the independent Linux Rust browser",
    )
    mcp.add_argument(
        "--native-binary",
        metavar="PATH",
        help="Rust executable for --engine native; also accepts AEROBROWSE_NATIVE_BINARY",
    )
    mcp.set_defaults(func=cmd_mcp)
    bench = sub.add_parser("bench")
    bench.add_argument("url")
    bench.set_defaults(func=cmd_bench)
    args = parser.parse_args()
    if args.command == "fetch" and args.block_resources is not None:
        if args.screenshot_dir is None:
            parser.error("--block-resources requires --screenshot-dir")
        try:
            parse_resources(args.block_resources)
        except AeroError as exc:
            parser.error(f"--block-resources: {exc.message}")
    if args.command == "mcp" and args.native_binary and args.engine != "native":
        parser.error("--native-binary requires --engine native")
    if args.command == "fetch" and len(args.url) > 1 and args.screenshot_dir is None:
        parser.error("multiple URLs require --screenshot-dir")
    if (
        args.command == "fetch"
        and args.concurrency is not None
        and args.screenshot_dir is None
    ):
        parser.error("--concurrency requires --screenshot-dir")
    if (
        args.command == "fetch"
        and (args.full_page or args.viewport)
        and not args.screenshot
        and args.screenshot_dir is None
    ):
        parser.error("--full-page or --viewport requires --screenshot")
    args.func(args)


if __name__ == "__main__":
    main()
