"""S-expression parser/writer tests: round-trips, escapes, errors."""

from pathlib import Path

import pytest
from pcbai_core.kicad.sexpr import (
    SexprError,
    child_value,
    children,
    dumps,
    first_child,
    parse,
    parse_file,
    quote,
    write_file,
)

TEMPLATE_DIR = Path(__file__).parents[2] / "packages" / "core" / "pcbai_core" / "kicad" / "templates"


def test_parse_simple():
    root = parse('(a (b 1 2) (c "hi there"))')
    assert root == [["a", ["b", "1", "2"], ["c", "hi there"]]]


def test_parse_empty_list():
    assert parse("(a ())") == [["a", []]]


def test_quoted_strings_with_escapes():
    root = parse(r'(x "line\nline \"q\" \\ end")')
    assert root[0][1] == 'line\nline "q" \\ end'


def test_unterminated_string():
    with pytest.raises(SexprError):
        parse('(a "never closed')


def test_unmatched_close():
    with pytest.raises(SexprError):
        parse("(a))")


def test_unclosed_open():
    with pytest.raises(SexprError):
        parse("(a (b")


def test_roundtrip_parse_write_parse():
    text = '(kicad_sch (version 20231120) (generator "eeschema") (symbol (lib_id "Device:R") (property "Reference" "R1") (property "Value" "10k")))'
    once = parse(text)
    twice = parse(dumps(once))
    assert once == twice


def test_roundtrip_blank_templates():
    for template in ("blank.kicad_sch", "blank.kicad_pcb"):
        original = parse_file(TEMPLATE_DIR / template)
        rewritten = parse(dumps(original))
        assert original == rewritten, f"template {template} did not round-trip"


def test_write_file_roundtrip(tmp_path):
    root = parse('(a (b "two words") (c 3))')
    out = tmp_path / "x.sexpr"
    write_file(out, root)
    assert parse_file(out) == root


def test_quote_helpers():
    assert quote('a"b') == '"a\\"b"'
    assert child_value(parse("(x (y 42))")[0], "y") == "42"
    assert first_child(parse("(x (y 42))")[0], "y") == ["y", "42"]
    assert children(parse("(x (y 1) (y 2))")[0], "y") == [["y", "1"], ["y", "2"]]


def test_atoms_with_unicode():
    root = parse('(x " ✓")')
    assert parse(dumps(root)) == root
