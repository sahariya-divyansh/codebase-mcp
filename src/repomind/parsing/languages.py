"""Language registry: which tree-sitter grammar parses a file and which node types matter.

Each grammar ships as its own wheel, so installs work offline and nothing is downloaded at
runtime. Adding a language means adding one LangSpec entry.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path
from typing import Any

import tree_sitter as ts


@dataclass(frozen=True)
class LangSpec:
    name: str
    extensions: tuple[str, ...]
    loader: Callable[[], Any]
    # node type -> symbol kind
    definitions: dict[str, str]
    # node type -> field holding the callee expression
    calls: dict[str, str]
    imports: tuple[str, ...] = ()
    comment_types: tuple[str, ...] = ("comment",)
    # field that names a definition when it is not "name" (e.g. Rust impl blocks)
    name_fields: dict[str, str] = field(default_factory=dict)
    # node types whose children hold the body (used to cut signatures)
    body_fields: tuple[str, ...] = ("body",)


def _py() -> Any:
    import tree_sitter_python as m

    return m.language()


def _js() -> Any:
    import tree_sitter_javascript as m

    return m.language()


def _ts() -> Any:
    import tree_sitter_typescript as m

    return m.language_typescript()


def _tsx() -> Any:
    import tree_sitter_typescript as m

    return m.language_tsx()


def _go() -> Any:
    import tree_sitter_go as m

    return m.language()


def _rust() -> Any:
    import tree_sitter_rust as m

    return m.language()


def _java() -> Any:
    import tree_sitter_java as m

    return m.language()


_JS_DEFS = {
    "function_declaration": "function",
    "generator_function_declaration": "function",
    "class_declaration": "class",
    "method_definition": "method",
}
_JS_CALLS = {"call_expression": "function", "new_expression": "constructor"}
_TS_DEFS = {
    **_JS_DEFS,
    "interface_declaration": "interface",
    "type_alias_declaration": "type",
    "enum_declaration": "enum",
    "abstract_class_declaration": "class",
}

LANGUAGES: tuple[LangSpec, ...] = (
    LangSpec(
        name="python",
        extensions=(".py", ".pyi"),
        loader=_py,
        definitions={"function_definition": "function", "class_definition": "class"},
        calls={"call": "function"},
        imports=("import_statement", "import_from_statement"),
    ),
    LangSpec(
        name="javascript",
        extensions=(".js", ".jsx", ".mjs", ".cjs"),
        loader=_js,
        definitions=_JS_DEFS,
        calls=_JS_CALLS,
        imports=("import_statement",),
    ),
    LangSpec(
        name="typescript",
        extensions=(".ts", ".mts", ".cts"),
        loader=_ts,
        definitions=_TS_DEFS,
        calls=_JS_CALLS,
        imports=("import_statement",),
    ),
    LangSpec(
        name="tsx",
        extensions=(".tsx",),
        loader=_tsx,
        definitions=_TS_DEFS,
        calls=_JS_CALLS,
        imports=("import_statement",),
    ),
    LangSpec(
        name="go",
        extensions=(".go",),
        loader=_go,
        definitions={
            "function_declaration": "function",
            "method_declaration": "method",
            "type_spec": "type",
        },
        calls={"call_expression": "function"},
        imports=("import_declaration",),
    ),
    LangSpec(
        name="rust",
        extensions=(".rs",),
        loader=_rust,
        definitions={
            "function_item": "function",
            "struct_item": "struct",
            "enum_item": "enum",
            "trait_item": "trait",
            "impl_item": "impl",
            "mod_item": "module",
        },
        calls={"call_expression": "function", "macro_invocation": "macro"},
        imports=("use_declaration",),
        comment_types=("line_comment", "block_comment"),
        name_fields={"impl_item": "type"},
    ),
    LangSpec(
        name="java",
        extensions=(".java",),
        loader=_java,
        definitions={
            "class_declaration": "class",
            "interface_declaration": "interface",
            "enum_declaration": "enum",
            "record_declaration": "record",
            "method_declaration": "method",
            "constructor_declaration": "constructor",
        },
        calls={"method_invocation": "name", "object_creation_expression": "type"},
        imports=("import_declaration",),
        comment_types=("line_comment", "block_comment"),
    ),
)

_BY_EXT = {ext: spec for spec in LANGUAGES for ext in spec.extensions}
_BY_NAME = {spec.name: spec for spec in LANGUAGES}


def language_for_path(path: Path | str) -> LangSpec | None:
    return _BY_EXT.get(Path(path).suffix.lower())


def get_spec(name: str) -> LangSpec:
    return _BY_NAME[name]


@cache
def get_parser(name: str) -> ts.Parser:
    return ts.Parser(ts.Language(get_spec(name).loader()))
