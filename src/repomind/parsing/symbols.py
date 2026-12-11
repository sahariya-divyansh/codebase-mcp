"""Extract definitions, call references and imports from a syntax tree.

A generic walker driven by LangSpec is used instead of per-language query files: it keeps the
language table small and gives us the scope chain (``Class.method``) for free, which both the
chunk headers and the symbol graph rely on.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

import tree_sitter as ts

from repomind.parsing.languages import LangSpec, get_parser

_MEMBER_FIELDS = ("attribute", "property", "field", "name")
_IDENT_TYPES = {
    "identifier",
    "type_identifier",
    "property_identifier",
    "field_identifier",
    "constant",
    "scoped_identifier",
}
_FUNCTION_VALUES = {"arrow_function", "function_expression", "function", "generator_function"}


@dataclass(frozen=True)
class Symbol:
    name: str
    qualname: str
    kind: str
    start_line: int  # 1-based, inclusive
    end_line: int
    start_byte: int
    end_byte: int
    signature: str
    docstring: str = ""
    parent: str | None = None


@dataclass(frozen=True)
class Reference:
    name: str
    line: int
    scope: str | None  # qualname of the enclosing definition, None at module level


@dataclass
class ParsedFile:
    language: str
    tree: ts.Tree
    source: bytes
    symbols: list[Symbol] = field(default_factory=list)
    references: list[Reference] = field(default_factory=list)
    imports: list[str] = field(default_factory=list)


def _text(node: ts.Node | None, source: bytes) -> str:
    if node is None:
        return ""
    return source[node.start_byte : node.end_byte].decode("utf-8", errors="replace")


def _definition_name(node: ts.Node, spec: LangSpec, source: bytes) -> str:
    name_node = node.child_by_field_name(spec.name_fields.get(node.type, "name"))
    if name_node is None:
        return ""
    # Rust `impl Trait for Type` names the block after the type; generics are noise here.
    return re.sub(r"<.*", "", _text(name_node, source)).strip()


def _callee_name(node: ts.Node | None, source: bytes) -> str:
    """Reduce a callee expression (``self.repo.save``, ``fmt.Println``) to its final name."""
    while node is not None:
        if node.type in _IDENT_TYPES:
            text = _text(node, source)
            return text.rsplit("::", 1)[-1]
        nxt = None
        for fname in _MEMBER_FIELDS:
            nxt = node.child_by_field_name(fname)
            if nxt is not None:
                break
        if nxt is None:
            named = [c for c in node.named_children if c.type in _IDENT_TYPES]
            nxt = named[-1] if named else None
        node = nxt
    return ""


def _signature(node: ts.Node, spec: LangSpec, source: bytes) -> str:
    end = node.end_byte
    for fname in spec.body_fields:
        body = node.child_by_field_name(fname)
        if body is not None:
            end = body.start_byte
            break
    sig = source[node.start_byte : end].decode("utf-8", errors="replace")
    sig = re.sub(r"\s+", " ", sig).strip().rstrip("{:").strip()
    return sig[:240]


def _docstring(node: ts.Node, spec: LangSpec, source: bytes) -> str:
    if spec.name == "python":
        body = node.child_by_field_name("body")
        if body is not None and body.named_child_count:
            first = body.named_children[0]
            if first.type == "expression_statement" and first.named_child_count:
                inner = first.named_children[0]
                if inner.type == "string":
                    return _clean_doc(_text(inner, source))
        return ""
    comments: list[str] = []
    anchor = (
        node.parent if node.parent is not None and node.parent.type.startswith("export") else node
    )
    prev = anchor.prev_named_sibling
    while (
        prev is not None
        and prev.type in spec.comment_types
        and anchor.start_point[0] - prev.end_point[0] <= 1
    ):
        comments.append(_text(prev, source))
        anchor, prev = prev, prev.prev_named_sibling
    return _clean_doc("\n".join(reversed(comments)))


def _clean_doc(raw: str) -> str:
    raw = re.sub(r"^[rbuf]*('''|\"\"\"|'|\")|('''|\"\"\"|'|\")$", "", raw.strip())
    lines = [re.sub(r"^\s*(///?|/\*\*?|\*/?|#)\s?", "", ln) for ln in raw.splitlines()]
    lines = [re.sub(r"\s*\*/\s*$", "", ln).strip() for ln in lines]
    text = "\n".join(ln for ln in lines if ln.strip())
    return text[:500]


def parse_source(source: bytes, spec: LangSpec) -> ParsedFile:
    tree = get_parser(spec.name).parse(source)
    parsed = ParsedFile(language=spec.name, tree=tree, source=source)
    _walk(tree.root_node, spec, source, parsed, scope=[])
    return parsed


def _walk(node: ts.Node, spec: LangSpec, source: bytes, out: ParsedFile, scope: list[str]) -> None:
    kind = spec.definitions.get(node.type)
    name = _definition_name(node, spec, source) if kind else ""

    # `const handler = async () => {}` is the idiomatic JS/TS function definition.
    if not kind and node.type == "variable_declarator":
        value = node.child_by_field_name("value")
        if value is not None and value.type in _FUNCTION_VALUES:
            kind, name = "function", _text(node.child_by_field_name("name"), source)

    pushed = False
    if kind and name:
        if kind == "function" and scope and spec.name != "go":
            kind = "method"
        outer = node
        # Include decorators / export keywords in the symbol's span.
        while outer.parent is not None and outer.parent.type in (
            "decorated_definition",
            "export_statement",
            "lexical_declaration",
            "variable_declaration",
        ):
            outer = outer.parent
        qualname = ".".join([*scope, name])
        out.symbols.append(
            Symbol(
                name=name,
                qualname=qualname,
                kind=kind,
                start_line=outer.start_point[0] + 1,
                end_line=outer.end_point[0] + 1,
                start_byte=outer.start_byte,
                end_byte=outer.end_byte,
                signature=_signature(node, spec, source),
                docstring=_docstring(node, spec, source),
                parent=".".join(scope) or None,
            )
        )
        scope.append(name)
        pushed = True
    elif node.type in spec.calls:
        callee = _callee_name(node.child_by_field_name(spec.calls[node.type]), source)
        if callee:
            out.references.append(
                Reference(callee, node.start_point[0] + 1, ".".join(scope) or None)
            )
    elif node.type in spec.imports:
        out.imports.append(re.sub(r"\s+", " ", _text(node, source)).strip())

    for child in node.children:
        _walk(child, spec, source, out, scope)
    if pushed:
        scope.pop()
