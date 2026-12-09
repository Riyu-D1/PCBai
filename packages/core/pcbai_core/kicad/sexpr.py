"""Small typed S-expression reader/writer used for KiCad files.

The parser is intentionally conservative: it preserves every token it reads and
never interprets or drops unknown nodes. Formatting is deterministic and close
to KiCad's idiomatic style, but byte-for-byte preservation is not promised after
a write. Round-trip tests compare parse trees and KiCad acceptance rather than
raw bytes.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import TypeAlias


class SAtom(str):
    """A string atom that remembers whether it was quoted in the source file.

    KiCad's grammar distinguishes quoted strings from bare symbols, so losing
    this distinction produces files KiCad cannot read. SAtom compares equal to
    plain strings, so existing comparisons and tests are unaffected.
    """

    def __new__(cls, value: str, quoted: bool = False) -> SAtom:
        obj = super().__new__(cls, value)
        obj.quoted = quoted  # type: ignore[attr-defined]
        return obj


Atom: TypeAlias = str
Node: TypeAlias = Atom | list["Node"]


class SexprError(ValueError):
    pass


@dataclass(frozen=True)
class Token:
    value: str
    quoted: bool
    line: int
    column: int


def tokenize(text: str) -> Iterator[Token]:
    i = 0
    line = 1
    col = 1
    n = len(text)
    while i < n:
        ch = text[i]
        if ch in " \t\r":
            i += 1
            col += 1
            continue
        if ch == "\n":
            i += 1
            line += 1
            col = 1
            continue
        if ch in "()":
            yield Token(ch, False, line, col)
            i += 1
            col += 1
            continue
        if ch == '"':
            start_line, start_col = line, col
            i += 1
            col += 1
            out: list[str] = []
            while i < n:
                ch = text[i]
                if ch == '"':
                    i += 1
                    col += 1
                    break
                if ch == "\\":
                    if i + 1 >= n:
                        raise SexprError(f"trailing backslash at {line}:{col}")
                    esc = text[i + 1]
                    mapping = {"n": "\n", "r": "\r", "t": "\t", '"': '"', "\\": "\\"}
                    out.append(mapping.get(esc, esc))
                    i += 2
                    col += 2
                    continue
                out.append(ch)
                if ch == "\n":
                    line += 1
                    col = 1
                else:
                    col += 1
                i += 1
            else:
                raise SexprError(f"unterminated string at {start_line}:{start_col}")
            yield Token("".join(out), True, start_line, start_col)
            continue
        start = i
        start_col = col
        while i < n and text[i] not in "() \t\r\n":
            i += 1
            col += 1
        yield Token(text[start:i], False, line, start_col)
    # EOF


def parse(text: str) -> list[Node]:
    tokens = iter(tokenize(text))
    root: list[Node] = []
    stack: list[list[Node]] = [root]
    for token in tokens:
        if token.value == "(" and not token.quoted:
            node: list[Node] = []
            stack[-1].append(node)
            stack.append(node)
        elif token.value == ")" and not token.quoted:
            if len(stack) == 1:
                raise SexprError(f"unmatched ')' at {token.line}:{token.column}")
            stack.pop()
        else:
            stack[-1].append(SAtom(token.value, token.quoted))
    if len(stack) != 1:
        raise SexprError("unclosed '(' at end of file")
    return root


def parse_file(path: str | Path) -> list[Node]:
    return parse(Path(path).read_text(encoding="utf-8"))


def needs_quote(atom: str) -> bool:
    return atom == "" or any(c.isspace() or c in '()"' for c in atom)


def quote(atom: str) -> str:
    return '"' + atom.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n") + '"'


_NUMERIC_RE = None


def _looks_numeric(atom: str) -> bool:
    try:
        float(atom)
        return True
    except ValueError:
        return False


_BARE_WORDS = {"yes", "no"}


def atom_text(atom: str) -> str:
    if not atom:
        return '""'
    if needs_quote(atom):
        return quote(atom)
    if isinstance(atom, SAtom):
        # Preserve the original quoting exactly; the source file knew best.
        return quote(atom) if getattr(atom, "quoted", False) else atom
    # New atoms (created by commands, not parsed): numbers and yes/no stay bare,
    # everything else is quoted because most KiCad value positions expect strings.
    if _looks_numeric(atom) or atom in _BARE_WORDS:
        return atom
    return quote(atom)


def _inline(node: list[Node]) -> bool:
    if len(node) > 6:
        return False
    return all(not isinstance(item, list) for item in node)


def head_text(atom: str) -> str:
    """Render the keyword in head position of a node: always bare when possible."""
    if isinstance(atom, SAtom) and getattr(atom, "quoted", False):
        return quote(atom)
    return quote(atom) if needs_quote(atom) else atom


def write_node(node: Node, indent: int = 0) -> str:
    "  " * indent
    if not isinstance(node, list):
        return atom_text(node)
    if not node:
        return "()"
    if _inline(node):
        parts = [head_text(node[0]) if isinstance(node[0], str) else write_node(node[0], indent)]
        parts.extend(write_node(x, indent) for x in node[1:])
        return "(" + " ".join(parts) + ")"
    lines = ["(" + (head_text(node[0]) if isinstance(node[0], str) else write_node(node[0], indent))]
    for item in node[1:]:
        if isinstance(item, list):
            rendered = write_node(item, indent + 1)
            lines.append("  " * (indent + 1) + rendered)
        else:
            lines[-1] += " " + write_node(item, indent)
    lines[-1] += ")"
    return "\n".join(lines)


def dumps(root: Iterable[Node]) -> str:
    return "\n".join(write_node(node) for node in root) + "\n"


def write_file(path: str | Path, root: Iterable[Node]) -> None:
    Path(path).write_text(dumps(root), encoding="utf-8")


def node_name(node: Node) -> str | None:
    if isinstance(node, list) and node and isinstance(node[0], str):
        return node[0]
    return None


def children(node: list[Node], name: str) -> list[list[Node]]:
    return [x for x in node if isinstance(x, list) and node_name(x) == name]


def first_child(node: list[Node], name: str) -> list[Node] | None:
    matches = children(node, name)
    return matches[0] if matches else None


def child_value(node: list[Node], name: str, default: str = "") -> str:
    child = first_child(node, name)
    if child is not None and len(child) > 1 and isinstance(child[1], str):
        return child[1]
    return default


def set_child_value(node: list[Node], name: str, value: str) -> None:
    child = first_child(node, name)
    if child is None:
        node.append([name, value])
    elif len(child) == 1:
        child.append(value)
    else:
        child[1] = value
