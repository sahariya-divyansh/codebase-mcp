"""Command line: ``repomind index|search|map|serve``."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from repomind import __version__


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="repomind", description=__doc__)
    parser.add_argument("--version", action="version", version=f"repomind {__version__}")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_index = sub.add_parser("index", help="build or refresh the index")
    p_index.add_argument("path", nargs="?", default=".")

    p_search = sub.add_parser("search", help="search the index")
    p_search.add_argument("query")
    p_search.add_argument("--path", default=".")
    p_search.add_argument("-k", type=int, default=5)

    p_map = sub.add_parser("map", help="print the ranked repository map")
    p_map.add_argument("path", nargs="?", default=".")
    p_map.add_argument("--tokens", type=int, default=1500)

    p_serve = sub.add_parser("serve", help="run the MCP server")
    p_serve.add_argument("--transport", choices=["stdio", "http"], default="stdio")
    p_serve.add_argument("--host", default="127.0.0.1")
    p_serve.add_argument("--port", type=int, default=8765)

    args = parser.parse_args(argv)

    if args.cmd == "serve":
        from repomind.server import run

        run(args.transport, args.host, args.port)
        return 0

    from repomind.formatting import format_hits
    from repomind.workspace import Workspace

    ws = Workspace(Path(args.path))
    if args.cmd == "index":
        report = ws.index(
            lambda i, n, msg: print(f"\r[{i}/{n}] {msg[:70]:<70}", end="", file=sys.stderr)
        )
        print(file=sys.stderr)
        print(report.summary())
    elif args.cmd == "search":
        print(format_hits(args.query, ws.search(args.query, k=args.k)))
    elif args.cmd == "map":
        print(ws.graph.repo_map(max_tokens=args.tokens))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
