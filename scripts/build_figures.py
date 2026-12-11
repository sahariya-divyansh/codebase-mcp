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
    context: str
    graph: str
    series_base: str  # benchmark: fixed-line baseline / weakest strategy
    series_ours: str  # benchmark: AST chunking / plain search
    series_context: str  # benchmark: task context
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
    context="#ca3a8c",
    graph="#6a4ce2",
    series_base="#f47230",
    series_ours="#257de0",
    series_context="#008a17",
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
    context="#e24d8b",
    graph="#9887ef",
    series_base="#e76624",
    series_ours="#338ced",
    series_context="#0aac23",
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
        1064,
        "repomind architecture",
        "An MCP client calls the repomind server. index_repository runs an incremental pipeline: "
        "discover files, Merkle diff, tree-sitter parse, cAST chunking and local embedding into "
        "one SQLite file holding files, symbols, chunks, vectors and notes. search_code fuses "
        "BM25, dense and symbol retrieval with reciprocal rank fusion. get_task_context funnels "
        "that evidence from files to symbols, expands one hop along the call graph, fits a token "
        "budget and orders the brief best-first and second-best-last. repo_map and symbol_context "
        "use a PageRank-ranked call graph, and query_index runs read-only SQL over the index.",
    )
    _arrowhead(svg, t)

    svg.rect(24, 16, 210, 66, fill=t.node, stroke=t.node_stroke, rx=10)
    svg.text(129, 42, "MCP client", size=15, fill=t.text, weight=600, anchor="middle")
    svg.text(
        129, 64, "Claude Code \u00b7 Cursor \u00b7 VS Code", size=12, fill=t.muted, anchor="middle"
    )
    _path(svg, t, "M129,82 L129,110")
    svg.text(137, 100, "MCP", size=10.5, fill=t.muted, weight=600)
    svg.text(
        1028, 44, "Runs entirely on your machine", size=14, fill=t.text, weight=600, anchor="end"
    )
    svg.text(
        1028,
        66,
        "one SQLite file \u00b7 local ONNX models \u00b7 no API keys",
        size=12,
        fill=t.muted,
        anchor="end",
    )

    svg.add('<g transform="translate(-228,72)">')

    svg.rect(252, 40, 210, 926, fill=t.lane, stroke=t.index, rx=12, sw=1.5)
    svg.text(357, 70, "repomind", size=17, fill=t.text, weight=700, anchor="middle")
    svg.text(357, 89, "MCP server \u00b7 stdio / HTTP", size=11.5, fill=t.muted, anchor="middle")

    _lane(svg, t, 40, 196, "INDEX  \u00b7  INCREMENTAL", t.index)
    svg.rect(500, 276, 756, 126, fill=t.lane, stroke=t.lane_stroke, rx=12)
    _lane(svg, t, 442, 176, "SEARCH  \u00b7  HYBRID", t.query)
    _lane(svg, t, 658, 160, "TASK CONTEXT  \u00b7  ONE CALL", t.context)
    _lane(svg, t, 858, 118, "GRAPH  \u00b7  NAVIGATION", t.graph)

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

    svg.add(f'<rect x="501" y="277" width="4" height="124" rx="2" fill="{t.store}"/>')
    svg.text(518, 320, "SQLite", size=15, fill=t.text, weight=700)
    svg.text(518, 341, ".repomind/", size=11.5, fill=t.muted, mono=True)
    svg.text(518, 358, "index.sqlite3", size=11.5, fill=t.muted, mono=True)
    svg.text(518, 379, "one file \u00b7 WAL", size=11.5, fill=t.muted)
    compartments = [
        ("files", "path \u2192 hash"),
        ("symbols + refs", "defs, call sites"),
        ("chunks", "FTS5 \u00b7 BM25"),
        ("vectors", "by chunk hash"),
        ("notes", "what agents learn"),
    ]
    cw, cx0 = 112, 640
    for i, (title, sub) in enumerate(compartments):
        x = cx0 + i * (cw + 12)
        _node(svg, t, x, 300, cw, 76, title, sub, t.store)
        if i < 4:
            _path(
                svg,
                t,
                f"M{COL_X[i] + COL_W / 2},178 L{COL_X[i] + COL_W / 2},250 L{x + cw / 2},250 L{x + cw / 2},298",
            )

    qx, qw = COL_X[0], 100
    rx, rw = COL_X[1] - 14, 124
    _node(svg, t, qx, 502, qw, 44, "query", "", t.query, mono_title=True)
    for j, (title, sub) in enumerate(
        [("BM25", "exact terms"), ("dense", "meaning"), ("symbol", "identifiers")]
    ):
        y = 474 + j * 32
        svg.rect(rx, y, rw, 28, fill=t.node, stroke=t.node_stroke, rx=6)
        svg.add(f'<rect x="{rx + 1}" y="{y + 1}" width="3" height="26" rx="1.5" fill="{t.query}"/>')
        svg.text(rx + 14, y + 13, title, size=12, fill=t.text, weight=600)
        svg.text(rx + 14, y + 24, sub, size=10, fill=t.muted)
        cy = y + 14
        _path(svg, t, f"M{qx + qw},524 C{qx + qw + 18},524 {rx - 18},{cy} {rx - 2},{cy}")
        _path(
            svg, t, f"M{rx + rw},{cy} C{rx + rw + 18},{cy} {COL_X[2] - 18},524 {COL_X[2] - 2},524"
        )
    _node(svg, t, COL_X[2], 494, COL_W, 60, "RRF fusion", "rank-based, k = 60", t.query)
    _node(svg, t, COL_X[3], 494, COL_W, 60, "Refine", "filter \u00b7 rerank \u00b7 cap", t.query)
    _node(svg, t, COL_X[4], 494, COL_W, 60, "Markdown", "path:line anchors", t.query)
    _path(svg, t, f"M{COL_X[2] + COL_W},524 L{COL_X[3] - 2},524")
    _path(svg, t, f"M{COL_X[3] + COL_W},524 L{COL_X[4] - 2},524")
    _path(svg, t, f"M{rx + rw / 2},402 L{rx + rw / 2},472", dash="4 4")
    svg.text(rx + rw / 2 + 8, 432, "reads", size=10.5, fill=t.muted)
    _path(svg, t, f"M{COL_X[4] + COL_W / 2},554 L{COL_X[4] + COL_W / 2},588 L464,588")
    svg.text(1010, 602, "results, token-budgeted", size=11, fill=t.muted, anchor="middle")

    funnel = [
        ("rank files", "evidence per file"),
        ("pick symbols", "the unit to read"),
        ("expand graph", "callers + callees"),
        ("fit budget", "full \u2192 preview \u2192 signature"),
        ("order", "best first and last"),
    ]
    for i, (title, sub) in enumerate(funnel):
        _node(svg, t, COL_X[i], 700, COL_W, 70, title, sub, t.context)
        if i:
            _path(svg, t, f"M{COL_X[i - 1] + COL_W},735 L{COL_X[i] - 2},735")
    _path(svg, t, f"M{COL_X[4] + COL_W / 2},770 L{COL_X[4] + COL_W / 2},792 L464,792")
    svg.text(
        1004, 786, "one brief that fits the context window", size=11, fill=t.muted, anchor="end"
    )
    notes_x = cx0 + 4 * (cw + 12) + cw / 2
    _path(svg, t, f"M{notes_x},376 L{notes_x},390 L1248,390 L1248,692", dash="4 4")
    svg.text(1240, 410, "notes", size=10.5, fill=t.muted, anchor="end")

    graph = [
        ("call refs", "from the index"),
        ("file graph", "weighted edges"),
        ("PageRank", "personalised"),
        ("repo_map", "fits a budget"),
        ("callers \u00b7 callees", "impact of a change"),
    ]
    for i, (title, sub) in enumerate(graph):
        _node(svg, t, COL_X[i], 886, COL_W, 56, title, sub, t.graph, mono_title=title == "repo_map")
        if i:
            _path(svg, t, f"M{COL_X[i - 1] + COL_W},914 L{COL_X[i] - 2},914")

    pills = [
        (101, "index_repository", t.index, COL_X[0] - 2),
        (145, "read_code", t.index, None),
        (298, "query_index", t.store, 498),
        (344, "find_symbol", t.store, 498),
        (390, "index_status", t.store, None),
        (502, "search_code", t.query, COL_X[0] - 2),
        (712, "get_task_context", t.context, COL_X[0] - 2),
        (758, "remember", t.context, None),
        (874, "repo_map", t.graph, COL_X[0] - 2),
        (920, "symbol_context", t.graph, COL_X[0] - 2),
    ]
    for y, label, accent, target in pills:
        mid = _pill(svg, t, y, label, accent)
        if target is not None:
            _path(svg, t, f"M446,{mid} L{target},{mid}")
    svg.text(357, 200, "read-only except", size=11, fill=t.muted, anchor="middle")
    svg.text(357, 216, "index_repository and remember", size=10.5, fill=t.muted, anchor="middle")
    svg.text(357, 440, "+ 1 resource  \u00b7  2 prompts", size=11.5, fill=t.muted, anchor="middle")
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


def localization(t: Theme, data: dict) -> str:
    """Grouped bars with bootstrap intervals: baseline vs search vs task context, per repository."""
    repos = [r for r in ("click", "flask", "werkzeug") if r in data]
    series = [
        ("most-common-file baseline", t.series_base),
        ("search_code", t.series_ours),
        ("get_task_context", t.series_context),
    ]
    width, height = 1000, 418
    svg = Svg(
        width,
        height,
        "Issue localization accuracy",
        "Hit@1 with bootstrap 95% intervals on issues mined from each repository's changelog and "
        "git history. get_task_context reaches 0.83 on click against 0.48 for search_code and a "
        "0.41 most-common-file baseline; on flask 0.62 against 0.59 and 0.38; on werkzeug all "
        "three retrieval strategies tie at 0.57 on only 14 items.",
    )
    lx = 24
    for name, color in series:
        svg.add(f'<rect x="{lx}" y="22" width="12" height="12" rx="3" fill="{color}"/>')
        svg.text(lx + 18, 33, name, size=13.5, fill=t.text)
        lx += 230
    svg.text(
        width - 24,
        33,
        "Hit@1 \u00b7 bars show bootstrap 95% intervals",
        size=12.5,
        fill=t.muted,
        anchor="end",
    )

    plot_x, plot_w, top = 150, width - 150 - 60, 72
    row_h, bar_h, gap = 26, 18, 34
    plot_h = len(repos) * (len(series) * row_h) + (len(repos) - 1) * gap
    for k in range(5):
        gx = plot_x + plot_w * k / 4
        svg.add(
            f'<line x1="{gx}" y1="{top - 8}" x2="{gx}" y2="{top + plot_h + 4}" '
            f'stroke="{t.grid}" stroke-width="1"/>'
        )
        svg.text(gx, top + plot_h + 22, f"{k / 4:g}", size=12, fill=t.muted, anchor="middle")
    for r, repo in enumerate(repos):
        block = data[repo]
        base_y = top + r * (len(series) * row_h + gap)
        svg.text(plot_x - 14, base_y + 16, repo, size=14, fill=t.text, weight=700, anchor="end")
        svg.text(
            plot_x - 14,
            base_y + 34,
            f"{block['items']} issues",
            size=11.5,
            fill=t.muted,
            anchor="end",
        )
        for i, (label, color) in enumerate(series):
            mean, lo, hi = block["strategies"][_match(block, label)]["Hit@1"]
            y = base_y + i * row_h
            bw = plot_w * mean
            svg.add(
                f'<path d="M{plot_x},{y} H{plot_x + max(bw - 4, 0)} Q{plot_x + bw},{y} '
                f"{plot_x + bw},{y + 4} V{y + bar_h - 4} Q{plot_x + bw},{y + bar_h} "
                f'{plot_x + max(bw - 4, 0)},{y + bar_h} H{plot_x} Z" fill="{color}"/>'
            )
            cy, x1, x2 = y + bar_h / 2, plot_x + plot_w * lo, plot_x + plot_w * hi
            svg.add(
                f'<line x1="{x1}" y1="{cy}" x2="{x2}" y2="{cy}" stroke="{t.text}" '
                f'stroke-width="1.5" opacity="0.55"/>'
            )
            for cap in (x1, x2):
                svg.add(
                    f'<line x1="{cap}" y1="{cy - 4}" x2="{cap}" y2="{cy + 4}" '
                    f'stroke="{t.text}" stroke-width="1.5" opacity="0.55"/>'
                )
            weight = 700 if label == "get_task_context" else 400
            svg.text(x2 + 8, cy + 4.5, f"{mean:.2f}", size=12.5, fill=t.text, weight=weight)
    svg.add(
        f'<line x1="{plot_x}" y1="{top - 8}" x2="{plot_x}" y2="{top + plot_h + 4}" '
        f'stroke="{t.muted}" stroke-width="1"/>'
    )
    return svg.render()


def _match(block: dict, label: str) -> str:
    for key in block["strategies"]:
        if key.startswith(label.split("_")[0]) and label.split("_")[0] in key:
            if label == "search_code" and key.startswith("search_code"):
                return key
            if label == "get_task_context" and key == "get_task_context":
                return key
            if label.startswith("most-common") and key.startswith("most-common"):
                return key
    return label


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    results = json.loads((ROOT / "eval" / "results.json").read_text())
    localization_data = json.loads((ROOT / "eval" / "localization.json").read_text())
    for theme in (LIGHT, DARK):
        (OUT / f"architecture-{theme.name}.svg").write_text(architecture(theme))
        (OUT / f"benchmark-{theme.name}.svg").write_text(benchmark(theme, results))
        (OUT / f"localization-{theme.name}.svg").write_text(localization(theme, localization_data))
    print(f"wrote figures to {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
