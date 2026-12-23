from __future__ import annotations

import pathlib
import struct
import subprocess

import pytest

from eel import etf
from eel.term import Atom
from eel.toolchain import find_erl

from platform_support import ROOT


def test_roundtrip_basic_terms():
    values = [
        Atom("ok"),
        Atom("my_error"),
        (Atom("ok"), [1, 2, 3], -5, 2**40, -(2**40)),
        {b"k": 1, Atom("a"): (b"x", [b"y", {2: b"z"}]), 3: []},
        3.25,
        -0.5,
        b"hello",
        b"",
        b"\x00\xff" * 35000,
    ]
    for value in values:
        encoded = etf.encode(value)
        if isinstance(value, bytes):
            raw = etf.encode(value, compress=False)
            assert raw[1] == 109
        decoded = etf.decode(encoded)
        assert decoded == value
        assert type(decoded) is type(value) or isinstance(value, (int, float))


def test_string_encodes_as_charlist():
    assert etf.decode(etf.encode("abc")) == [97, 98, 99]
    assert etf.decode(etf.encode("")) == []


def test_bytes_inside_deep_list_uses_raw_tail():
    deep = b"payload"
    for _ in range(150):
        deep = [deep]
    decoded = etf.decode(etf.encode(deep))
    for _ in range(150):
        assert isinstance(decoded, list) and len(decoded) == 1
        decoded = decoded[0]
    assert decoded == b"payload"


def test_bytes_at_top_level_and_nested_depth_boundary():
    for pad in range(95, 105):
        term = b"bin"
        for _ in range(pad):
            term = (b"leaf", term, [b"item"])
        assert etf.decode(etf.encode(term, compress=False)) == term


def test_large_big_ext_roundtrip():
    for value in (10**200, -(10**300), 2**3000, -(2**9000), 2**2040, 2**2048):
        raw = etf.encode(value, compress=False)
        assert raw[1] == (111 if value.bit_length() // 8 + 1 > 255 else 110)
        assert etf.decode(etf.encode(value)) == value


def test_decode_errors():
    with pytest.raises(ValueError):
        etf.decode(b"\x00" + bytes([etf.SMALL_INTEGER_EXT, 1]))
    with pytest.raises(ValueError, match="trailing bytes after ETF term"):
        etf.decode(etf.encode(1, compress=False) + b"\x00")
    with pytest.raises(ValueError, match="truncated ETF"):
        etf.decode(bytes([131, 109, 0, 0, 0, 5, 1, 2]))
    # Improper list: LIST_EXT len=1 with head 1 and non-empty tail 2
    improper = bytes([131, 108]) + struct.pack(">I", 1) + bytes([97, 1, 97, 2])
    with pytest.raises(ValueError, match="improper ETF list"):
        etf.decode(improper)
    # STRING_EXT tail is still a list — valid
    assert etf.decode(bytes([131, 107, 0, 2, 65, 66])) == [65, 66]
    # Excessive nesting must raise ValueError, not RecursionError
    nested = bytes([131]) + bytes([etf.SMALL_TUPLE_EXT, 1]) * 50
    with pytest.raises(ValueError, match="ETF term too deep"):
        etf.decode(nested, max_depth=10)


def test_decode_unhashable_map_key():
    raw = (
        bytes([131, etf.MAP_EXT])
        + struct.pack(">I", 1)
        + bytes([etf.LIST_EXT]) + struct.pack(">I", 1) + bytes([97, 1, 106])
        + bytes([97, 2])
    )
    with pytest.raises(ValueError):
        etf.decode(raw)


def test_decode_frame_helper():
    frame_body = etf.encode((Atom("reply"), 1, Atom("ok"), b"x", b""))
    frame = struct.pack(">I", len(frame_body)) + frame_body
    assert etf.decode_frame(frame) == (Atom("reply"), 1, Atom("ok"), b"x", b"")


def test_cross_check_with_real_erl(tmp_path: pathlib.Path):
    erl = find_erl()
    assert erl is not None
    big = int("9" * 1100)
    term = {
        Atom("big"): big,
        Atom("neg"): -big,
        Atom("bins"): [b"hello", b"", b"\x00\xff" * 1000],
        Atom("tuple"): (Atom("ok"), [1, 2, 3]),
    }
    etf_file = tmp_path / "in.etf"
    out_file = tmp_path / "out.etf"
    comp_file = tmp_path / "comp.etf"
    etf_file.write_bytes(etf.encode(term))

    expr = (
        f'{{ok, B}} = file:read_file("{etf_file}"), '
        "T = binary_to_term(B), "
        'true = is_binary(lists:nth(1, maps:get(bins, T))), '
        f'{big} =:= maps:get(big, T), '
        f'(-{big}) =:= maps:get(neg, T), '
        'ok = file:write_file("' + str(out_file) + '", term_to_binary(T)), '
        'ok = file:write_file("' + str(comp_file) + '", term_to_binary(T, [compressed])), '
        'io:format("~s", [<<"ok">>]), halt(0).'
    )
    proc = subprocess.run(
        [erl, "-noshell", "-eval", expr], cwd=tmp_path, capture_output=True, timeout=60
    )
    assert proc.returncode == 0, proc.stderr
    assert b"ok" in proc.stdout
    assert etf.decode(out_file.read_bytes()) == term
    assert etf.decode(comp_file.read_bytes()) == term


from platform_support import needs_erl, run_module  # noqa: E402


@needs_erl
def test_big_int_1100_digits_literal_on_beam():
    big = int("9" * 1100)
    src = f"def value():\n    {big}\ndef neg():\n    -{big}\n"
    assert run_module(src, ["m:value()", "m:neg()"]) == [str(big), str(-big)]
