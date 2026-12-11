"""Generate the README figures (architecture + benchmark) as light and dark SVGs.

    python scripts/build_figures.py

Figures are plain SVG built from code, so they stay crisp at any size, diff cleanly in git,
and can be regenerated whenever the pipeline or the benchmark numbers change. The benchmark
chart reads eval/results.json.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from html import escape
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "assets"

SANS = "-apple-system,BlinkMacSystemFont,'Segoe UI','Noto Sans',Helvetica,Arial,sans-serif"
MONO = "ui-monospace,SFMono-Regular,'SF Mono',Menlo,Consolas,'Liberation Mono',monospace"


@dataclass(frozen=True)
class Theme:
    name: str
    text: str
    muted: str
    line: str
    node: str
    node_stroke: str
    lane: str
    lane_stroke: str
    index: str  # accent per pipeline stage
    store: str
    query: str
    graph: str
    series_base: str  # benchmark: fixed-line baseline
    series_ours: str  # benchmark: AST chunking
    grid: str


LIGHT = Theme(
    name="light",
    text="#1f2328",
    muted="#59636e",
    line="#818b98",
    node="#ffffff",
    node_stroke="#d1d9e0",
    lane="#f6f8fa",
    lane_stroke="#d1d9e0",
    index="#257de0",
    store="#f47230",
    query="#00a37f",
    graph="#6a4ce2",
    series_base="#f47230",
    series_ours="#257de0",
    grid="#e6eaef",
)
DARK = Theme(
    name="dark",
    text="#e6edf3",
    muted="#9198a1",
    line="#6e7681",
    node="#151b23",
    node_stroke="#3d444d",
    lane="#0f141a",
    lane_stroke="#2a313a",
    index="#338ced",
    store="#e76624",
    query="#00a888",
    graph="#9887ef",
    series_base="#e76624",
    series_ours="#338ced",
    grid="#262c34",
)


class Svg:
    def __init__(self, width: int, height: int, title: str, desc: str) -> None:
        self.w, self.h = width, height
        self.parts: list[str] = []
        self.title, self.desc = title, desc

    def add(self, s: str) -> None:
        self.parts.append(s)

    def text(
        self,
        x: float,
        y: float,
        s: str,
        *,
        size: float = 13,
        fill: str,
        weight: int = 400,
        anchor: str = "start",
        mono: bool = False,
        spacing: float = 0,
    ) -> None:
        family = MONO if mono else SANS
        ls = f' letter-spacing="{spacing}"' if spacing else ""
        self.add(
            f'<text x="{x}" y="{y}" font-family="{family}" font-size="{size}" font-weight="{weight}" '
            f'fill="{fill}" text-anchor="{anchor}"{ls}>{escape(s)}</text>'
        )

    def rect(
        self,
        x: float,
        y: float,
        w: float,
        h: float,
        *,
        fill: str,
        stroke: str = "none",
        rx: float = 8,
        sw: float = 1,
        dash: str = "",
    ) -> None:
        d = f' stroke-dasharray="{dash}"' if dash else ""
        self.add(
            f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{rx}" fill="{fill}" '
            f'stroke="{stroke}" stroke-width="{sw}"{d}/>'
        )

    def render(self) -> str:
        head = (
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{self.w}" height="{self.h}" '
            f'viewBox="0 0 {self.w} {self.h}" role="img" aria-labelledby="t d">'
            f'<title id="t">{escape(self.title)}</title><desc id="d">{escape(self.desc)}</desc>'
        )
        return head + "".join(self.parts) + "</svg>\n"


# --------------------------------------------------------------------------------------------
# Architecture
# --------------------------------------------------------------------------------------------

COL_X = [516 + i * 148 for i in range(5)]  # five columns inside the pipeline lanes
COL_W = 132


def _arrowhead(svg: Svg, t: Theme) -> None:
    svg.add(
        f'<defs><marker id="ah-{t.name}" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" '
        f'markerHeight="7" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="{t.line}"/>'
        "</marker></defs>"
    )


def _path(svg: Svg, t: Theme, d: str, *, dash: str = "", head: bool = True) -> None:
    extra = f' stroke-dasharray="{dash}"' if dash else ""
    marker = f' marker-end="url(#ah-{t.name})"' if head else ""
    svg.add(f'<path d="{d}" fill="none" stroke="{t.line}" stroke-width="1.5"{extra}{marker}/>')


def _node(
    svg: Svg,
    t: Theme,
    x: float,
    y: float,
    w: float,
    h: float,
    title: str,
    sub: str,
    accent: str,
    *,
    mono_title: bool = False,
) -> None:
    svg.rect(x, y, w, h, fill=t.node, stroke=t.node_stroke)
    svg.add(f'<rect x="{x + 1}" y="{y + 1}" width="{w - 2}" height="4" rx="2" fill="{accent}"/>')
    cy = y + h / 2
    if sub:
        svg.text(
            x + w / 2,
            cy + 1,
            title,
            size=14,
            fill=t.text,
            weight=600,
            anchor="middle",
            mono=mono_title,
        )
        svg.text(x + w / 2, cy + 19, sub, size=12, fill=t.muted, anchor="middle")
    else:
        svg.text(
            x + w / 2,
            cy + 6,
            title,
            size=14,
            fill=t.text,
            weight=600,
            anchor="middle",
            mono=mono_title,
        )


def _lane(svg: Svg, t: Theme, y: float, h: float, label: str, accent: str) -> None:
    svg.rect(500, y, 756, h, fill=t.lane, stroke=t.lane_stroke, rx=12)
    svg.add(f'<circle cx="{522}" cy="{y + 20}" r="4" fill="{accent}"/>')
    svg.text(533, y + 24, label, size=11.5, fill=t.muted, weight=600, spacing=0.8)


def _pill(svg: Svg, t: Theme, y: float, label: str, accent: str) -> float:
    svg.rect(268, y, 178, 32, fill=t.node, stroke=t.node_stroke, rx=6)
    svg.add(f'<rect x="268" y="{y + 8}" width="3" height="16" rx="1.5" fill="{accent}"/>')
    svg.text(282, y + 21, label, size=13, fill=t.text, mono=True)
    return y + 16


def architecture(t: Theme) -> str:
    svg = Svg(
        1052,
        872,
        "repomind architecture",
        "An MCP client talks to the repomind server. index_repository runs an incremental "
        "pipeline: discover files, Merkle diff, tree-sitter parse, cAST chunking and local "
        "embedding into one SQLite file. search_code runs BM25, dense and symbol retrieval, "
        "fuses them with reciprocal rank fusion and returns Markdown anchored to path:line. "
        "repo_map and symbol_context use a call-reference graph ranked with PageRank.",
    )
    _arrowhead(svg, t)

    # MCP client, above the server column
    svg.rect(24, 16, 210, 66, fill=t.node, stroke=t.node_stroke, rx=10)
    svg.text(129, 42, "MCP client", size=15, fill=t.text, weight=600, anchor="middle")
    svg.text(129, 64, "Claude Code · Cursor · VS Code", size=12, fill=t.muted, anchor="middle")
    _path(svg, t, "M129,82 L129,110")
    svg.text(137, 100, "MCP", size=10.5, fill=t.muted, weight=600)
    svg.text(
        1028, 44, "Runs entirely on your machine", size=14, fill=t.text, weight=600, anchor="end"
    )
    svg.text(
        1028,
        66,
        "one SQLite file · local ONNX models · no API keys",
        size=12,
        fill=t.muted,
        anchor="end",
    )

    # Everything else is laid out on the original grid, shifted left and down.
    svg.add('<g transform="translate(-228,72)">')

    # Server
    svg.rect(252, 40, 210, 746, fill=t.lane, stroke=t.index, rx=12, sw=1.5)
    svg.text(357, 70, "repomind", size=17, fill=t.text, weight=700, anchor="middle")
    svg.text(357, 89, "MCP server · stdio / HTTP", size=11.5, fill=t.muted, anchor="middle")

    # Lanes
    _lane(svg, t, 40, 196, "INDEX  ·  INCREMENTAL", t.index)
    svg.rect(500, 276, 756, 118, fill=t.lane, stroke=t.lane_stroke, rx=12)
    _lane(svg, t, 434, 200, "QUERY  ·  HYBRID", t.query)
    _lane(svg, t, 674, 112, "GRAPH  ·  NAVIGATION", t.graph)

    # Index lane
    stages = [
        ("Discover", "honours .gitignore"),
        ("Merkle diff", "changed files only"),
        ("tree-sitter", "6 languages"),
        ("cAST chunker", "+ scope header"),
        ("Embed", "local ONNX model"),
    ]
    for i, (title, sub) in enumerate(stages):
        _node(svg, t, COL_X[i], 82, COL_W, 96, title, sub, t.index)
        if i:
            _path(svg, t, f"M{COL_X[i - 1] + COL_W},130 L{COL_X[i] - 2},130")

    # Store
    svg.add(f'<rect x="501" y="277" width="4" height="116" rx="2" fill="{t.store}"/>')
    svg.text(518, 318, "SQLite", size=15, fill=t.text, weight=700)
    svg.text(518, 339, ".repomind/", size=11.5, fill=t.muted, mono=True)
    svg.text(518, 356, "index.sqlite3", size=11.5, fill=t.muted, mono=True)
    svg.text(518, 377, "one file · WAL", size=11.5, fill=t.muted)
    compartments = [
        ("files", "path → content hash"),
        ("symbols + refs", "defs, call sites"),
        ("chunks", "FTS5 · BM25 index"),
        ("vectors", "keyed by chunk hash"),
    ]
    for i, (title, sub) in enumerate(compartments, start=1):
        _node(svg, t, COL_X[i], 300, COL_W, 72, title, sub, t.store)
        _path(svg, t, f"M{COL_X[i] + COL_W / 2},178 L{COL_X[i] + COL_W / 2},298")

    # Query lane
    qx, qw = COL_X[0], 100  # narrower query node and retrievers leave room for fan-out arrows
    rx, rw = COL_X[1] - 14, 124
    _node(svg, t, qx, 516, qw, 44, "query", "", t.query, mono_title=True)
    retrievers = [("BM25", "exact terms"), ("dense", "meaning"), ("symbol", "identifiers")]
    for j, (title, sub) in enumerate(retrievers):
        y = 468 + j * 46
        svg.rect(rx, y, rw, 40, fill=t.node, stroke=t.node_stroke)
        svg.add(f'<rect x="{rx + 1}" y="{y + 1}" width="3" height="38" rx="1.5" fill="{t.query}"/>')
        svg.text(rx + 16, y + 17, title, size=13, fill=t.text, weight=600)
        svg.text(rx + 16, y + 32, sub, size=11, fill=t.muted)
        cy = y + 20
        _path(svg, t, f"M{qx + qw},538 C{qx + qw + 18},538 {rx - 18},{cy} {rx - 2},{cy}")
        _path(
            svg, t, f"M{rx + rw},{cy} C{rx + rw + 18},{cy} {COL_X[2] - 18},538 {COL_X[2] - 2},538"
        )
    _node(svg, t, COL_X[2], 508, COL_W, 60, "RRF fusion", "rank-based, k = 60", t.query)
    _node(svg, t, COL_X[3], 508, COL_W, 60, "Refine", "filter · rerank · cap", t.query)
    _node(svg, t, COL_X[4], 508, COL_W, 60, "Markdown", "path:line anchors", t.query)
    _path(svg, t, f"M{COL_X[2] + COL_W},538 L{COL_X[3] - 2},538")
    _path(svg, t, f"M{COL_X[3] + COL_W},538 L{COL_X[4] - 2},538")
    # store feeds retrievers
    _path(svg, t, f"M{rx + rw / 2},394 L{rx + rw / 2},466", dash="4 4")
    svg.text(rx + rw / 2 + 8, 424, "reads", size=10.5, fill=t.muted)
    # results return to the server
    _path(svg, t, f"M{COL_X[4] + COL_W / 2},568 L{COL_X[4] + COL_W / 2},614 L464,614")
    svg.text(1010, 628, "results, token-budgeted", size=11, fill=t.muted, anchor="middle")

    # Graph lane
    graph = [
        ("call refs", "from the index"),
        ("file graph", "weighted edges"),
        ("PageRank", "personalised"),
        ("repo_map", "fits a token budget"),
        ("callers · callees", "impact of a change"),
    ]
    for i, (title, sub) in enumerate(graph):
        mono = title in ("repo_map",)
        _node(svg, t, COL_X[i], 702, COL_W, 56, title, sub, t.graph, mono_title=mono)
    for i in range(1, 4):
        _path(svg, t, f"M{COL_X[i - 1] + COL_W},730 L{COL_X[i] - 2},730")
    _path(
        svg,
        t,
        f"M{COL_X[0] + COL_W / 2},758 L{COL_X[0] + COL_W / 2},772 L{COL_X[4] + COL_W / 2},772 "
        f"L{COL_X[4] + COL_W / 2},761",
        head=True,
    )

    # Tools, aligned with the lane each one drives
    y = _pill(svg, t, 101, "index_repository", t.index)
    _path(svg, t, f"M446,{y} L{COL_X[0] - 2},{y}")
    _pill(svg, t, 145, "read_code", t.index)
    y = _pill(svg, t, 298, "find_symbol", t.store)
    _path(svg, t, f"M446,{y} L498,{y}")
    y = _pill(svg, t, 344, "index_status", t.store)
    _path(svg, t, f"M446,{y} L498,{y}")
    y = _pill(svg, t, 522, "search_code", t.query)
    _path(svg, t, f"M446,{y} L{COL_X[0] - 2},{y}")
    y = _pill(svg, t, 690, "repo_map", t.graph)
    _path(svg, t, f"M446,{y} L{COL_X[0] - 2},{y}")
    y = _pill(svg, t, 736, "symbol_context", t.graph)
    _path(svg, t, f"M446,{y} L{COL_X[0] - 2},{y}")
    svg.text(357, 214, "read-only except", size=11, fill=t.muted, anchor="middle")
    svg.text(357, 230, "index_repository", size=11, fill=t.muted, anchor="middle", mono=True)
    svg.text(357, 440, "+ 1 resource", size=11.5, fill=t.muted, anchor="middle")
    svg.text(357, 458, "+ 2 prompts", size=11.5, fill=t.muted, anchor="middle")
    svg.add("</g>")
    return svg.render()


# --------------------------------------------------------------------------------------------
# Benchmark chart
# --------------------------------------------------------------------------------------------


def benchmark(t: Theme, results: dict) -> str:
    model = "jinaai/jina-embeddings-v2-base-code"
    rows = {(r["chunking"], r["retrieval"]): r for r in results["runs"][model]}
    groups = ["BM25", "Dense", "BM25 + Dense (RRF)"]
    labels = {"BM25": "BM25", "Dense": "Dense vectors", "BM25 + Dense (RRF)": "Hybrid (RRF)"}
    metrics = [("hit1", "Hit@1", "right code ranked first"), ("mrr", "MRR", "mean reciprocal rank")]

    width, height = 1000, 318
    svg = Svg(
        width,
        height,
        "Retrieval benchmark",
        "Hit@1 and MRR on 40 Flask queries. AST (cAST) chunking beats fixed 40-line chunks "
        "for every retriever; hybrid retrieval with AST chunks scores Hit@1 0.750 and MRR "
        "0.850 versus 0.600 and 0.746 for 40-line chunks with dense vectors.",
    )

    # legend
    lx = 24
    for color, name in [
        (t.series_base, "Fixed 40-line chunks"),
        (t.series_ours, "AST chunks (cAST)"),
    ]:
        svg.add(f'<rect x="{lx}" y="22" width="12" height="12" rx="3" fill="{color}"/>')
        svg.text(lx + 18, 33, name, size=13.5, fill=t.text)
        lx += 196
    svg.text(
        width - 24,
        33,
        f"Flask 3.1.0 · {results['queries']} queries · {model.split('/')[1]}",
        size=12.5,
        fill=t.muted,
        anchor="end",
    )

    panel_w, gap = 466, 20
    label_w = 112
    bar_h, pair_gap, group_gap = 21, 2, 24
    top = 92
    for p, (key, name, sub) in enumerate(metrics):
        x0 = 24 + p * (panel_w + gap)
        plot_x = x0 + label_w
        plot_w = panel_w - label_w - 52
        svg.text(x0, 72, name, size=16, fill=t.text, weight=700)
        svg.text(x0 + (55 if key == "hit1" else 45), 72, sub, size=13, fill=t.muted)
        # grid
        plot_h = len(groups) * (2 * bar_h + pair_gap) + (len(groups) - 1) * group_gap
        for k in range(5):
            gx = plot_x + plot_w * k / 4
            svg.add(
                f'<line x1="{gx}" y1="{top - 6}" x2="{gx}" y2="{top + plot_h + 4}" stroke="{t.grid}" stroke-width="1"/>'
            )
            svg.text(
                gx,
                top + plot_h + 22,
                f"{k / 4:.2f}".rstrip("0").rstrip(".") if k else "0",
                size=12,
                fill=t.muted,
                anchor="middle",
            )
        for g, group in enumerate(groups):
            gy = top + g * (2 * bar_h + pair_gap + group_gap)
            svg.text(
                plot_x - 12, gy + bar_h + 6, labels[group], size=13.5, fill=t.text, anchor="end"
            )
            for s, (chunking, color) in enumerate(
                [("lines", t.series_base), ("cast", t.series_ours)]
            ):
                value = rows[(chunking, group)][key]
                by = gy + s * (bar_h + pair_gap)
                bw = plot_w * value
                # square at the baseline, 4px rounded data end
                svg.add(
                    f'<path d="M{plot_x},{by} H{plot_x + bw - 4} Q{plot_x + bw},{by} {plot_x + bw},{by + 4} '
                    f'V{by + bar_h - 4} Q{plot_x + bw},{by + bar_h} {plot_x + bw - 4},{by + bar_h} H{plot_x} Z" '
                    f'fill="{color}"/>'
                )
                weight = 700 if (chunking == "cast" and group == groups[-1]) else 400
                svg.text(
                    plot_x + bw + 6, by + 15.5, f"{value:.3f}", size=13, fill=t.text, weight=weight
                )
        svg.add(
            f'<line x1="{plot_x}" y1="{top - 6}" x2="{plot_x}" y2="{top + plot_h + 4}" stroke="{t.muted}" stroke-width="1"/>'
        )
    return svg.render()


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    results = json.loads((ROOT / "eval" / "results.json").read_text())
    for theme in (LIGHT, DARK):
        (OUT / f"architecture-{theme.name}.svg").write_text(architecture(theme))
        (OUT / f"benchmark-{theme.name}.svg").write_text(benchmark(theme, results))
    print(f"wrote figures to {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
