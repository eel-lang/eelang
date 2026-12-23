"""ETF (External Term Format): eel forms → a binary for Erlang.

An important detail: a Python `str` in the forms is a **charlist**, not a binary. In the forms
strings live in `{string, L, "chars"}` and `{file, L, "path"}`, and `compile:forms` expects a
list of codes there.
"""

from __future__ import annotations

import struct
import zlib

from .term import Atom

VERSION = 131

NEW_FLOAT_EXT = 70
SMALL_INTEGER_EXT = 97
INTEGER_EXT = 98
SMALL_BIG_EXT = 110
LARGE_BIG_EXT = 111
BINARY_EXT = 109
ATOM_EXT = 100
SMALL_ATOM_EXT = 115
ATOM_UTF8_EXT = 118
SMALL_ATOM_UTF8_EXT = 119
SMALL_TUPLE_EXT = 104
LARGE_TUPLE_EXT = 105
NIL_EXT = 106
STRING_EXT = 107
LIST_EXT = 108
MAP_EXT = 116
COMPRESSED = 80

INT32_MIN, INT32_MAX = -(2**31), 2**31 - 1


def encode(term, compress: bool = True) -> bytes:
    """A term → an ETF blob (with ``131`` in front), zlib-compressed when that pays off."""
    body = bytearray()
    _encode(body, term)
    raw = bytes(body)
    if compress:
        packed = zlib.compress(raw, 6)
        if len(packed) < len(raw):
            return bytes([VERSION, COMPRESSED]) + struct.pack(">I", len(raw)) + packed
    return bytes([VERSION]) + raw


def _atom(out: bytearray, name: str) -> None:
    encoded = name.encode("utf-8")
    if len(encoded) < 256:
        out += bytes([SMALL_ATOM_UTF8_EXT, len(encoded)])
    else:
        out += bytes([ATOM_UTF8_EXT]) + struct.pack(">H", len(encoded))
    out += encoded


def _binary_ext(out: bytearray, term: bytes) -> None:
    out += bytes([BINARY_EXT]) + struct.pack(">I", len(term)) + term


def _map(out: bytearray, term: dict, depth: int) -> None:
    out += bytes([MAP_EXT]) + struct.pack(">I", len(term))
    for key, value in term.items():
        _nest(out, key, depth - 1)
        _nest(out, value, depth - 1)


def _integer(out: bytearray, value: int) -> None:
    if 0 <= value < 256:
        out += bytes([SMALL_INTEGER_EXT, value])
    elif INT32_MIN <= value <= INT32_MAX:
        out += bytes([INTEGER_EXT]) + struct.pack(">i", value)
    else:
        sign = 1 if value < 0 else 0
        magnitude = -value if value < 0 else value
        raw = magnitude.to_bytes((magnitude.bit_length() + 7) // 8, "little")
        if len(raw) <= 255:
            out += bytes([SMALL_BIG_EXT, len(raw), sign]) + raw
        else:
            out += bytes([LARGE_BIG_EXT]) + struct.pack(">I", len(raw)) + bytes([sign]) + raw


_DEEP = 100


class _RawTail:
    __slots__ = ("data",)

    def __init__(self, data: bytes):
        self.data = data


def _encode(out: bytearray, term) -> None:
    _nest(out, term, _DEEP)


def _nest(out: bytearray, term, depth: int) -> None:
    if depth == 0:
        _deep(out, term)
    elif isinstance(term, Atom):
        _atom(out, str(term))
    elif isinstance(term, int):
        _integer(out, term)
    elif isinstance(term, float):
        out += bytes([NEW_FLOAT_EXT]) + struct.pack(">d", term)
    elif isinstance(term, bytes):
        _binary_ext(out, term)
    elif isinstance(term, str):
        _chars(out, term)
    elif isinstance(term, list):
        out += bytes([LIST_EXT]) + struct.pack(">I", len(term))
        for item in term:
            _nest(out, item, depth - 1)
        out += bytes([NIL_EXT])
    elif isinstance(term, tuple):
        _tuple_head(out, term)
        for item in term:
            _nest(out, item, depth - 1)
    elif isinstance(term, dict):
        _map(out, term, depth)
    else:
        raise TypeError(f"cannot encode {type(term).__name__} as an Erlang term")


def _deep(out: bytearray, term) -> None:
    work = [term]
    while work:
        term = work.pop()
        if isinstance(term, _RawTail):
            out += term.data
        elif isinstance(term, Atom):
            _atom(out, str(term))
        elif isinstance(term, int):
            _integer(out, term)
        elif isinstance(term, float):
            out += bytes([NEW_FLOAT_EXT]) + struct.pack(">d", term)
        elif isinstance(term, bytes):
            _binary_ext(out, term)
        elif isinstance(term, str):
            _chars(out, term)
        elif isinstance(term, list):
            out += bytes([LIST_EXT]) + struct.pack(">I", len(term))
            work.append(_RawTail(bytes([NIL_EXT])))
            work.extend(reversed(term))
        elif isinstance(term, tuple):
            _tuple_head(out, term)
            work.extend(reversed(term))
        elif isinstance(term, dict):
            out += bytes([MAP_EXT]) + struct.pack(">I", len(term))
            for key, value in reversed(list(term.items())):
                work.append(value)
                work.append(key)
        else:
            raise TypeError(f"cannot encode {type(term).__name__} as an Erlang term")


def _chars(out: bytearray, text: str) -> None:
    out += bytes([LIST_EXT]) + struct.pack(">I", len(text))
    for char in text:
        _integer(out, ord(char))
    out += bytes([NIL_EXT])


def _tuple_head(out: bytearray, term: tuple) -> None:
    if len(term) < 256:
        out += bytes([SMALL_TUPLE_EXT, len(term)])
    else:
        out += bytes([LARGE_TUPLE_EXT]) + struct.pack(">I", len(term))


class _Reader:
    __slots__ = ("data", "pos")

    def __init__(self, data):
        self.data = memoryview(data)
        self.pos = 0

    def read(self, n: int):
        if n < 0 or self.pos + n > len(self.data):
            raise ValueError("truncated ETF")
        out = self.data[self.pos:self.pos + n]
        self.pos += n
        return out

    def u8(self) -> int:
        return self.read(1)[0]

    def u16(self) -> int:
        return int.from_bytes(self.read(2), "big")

    def u32(self) -> int:
        return int.from_bytes(self.read(4), "big")


def decode(data: bytes, max_depth: int = 2000):
    r = _Reader(data)
    if len(r.data) == 0 or r.u8() != VERSION:
        raise ValueError("ETF term must start with version byte 131")
    tag = r.u8()
    if tag == COMPRESSED:
        usize = r.u32()
        rest = bytes(r.read(len(r.data) - r.pos))
        try:
            unpacked = zlib.decompress(rest)
        except zlib.error as exc:
            raise ValueError(f"invalid compressed ETF: {exc}") from exc
        if len(unpacked) != usize:
            raise ValueError("uncompressed ETF size mismatch")
        ur = _Reader(unpacked)
        term = _dec(ur, 0, max_depth)
        if ur.pos != len(ur.data):
            raise ValueError("trailing bytes after ETF term")
        if r.pos != len(r.data):
            raise ValueError("trailing bytes after ETF term")
        return term
    term = _dec_tag(r, tag, 0, max_depth)
    if r.pos != len(r.data):
        raise ValueError("trailing bytes after ETF term")
    return term


def decode_frame(frame: bytes):
    if len(frame) < 4:
        raise ValueError("truncated ETF frame header")
    (length,) = struct.unpack(">I", frame[:4])
    if len(frame) != 4 + length:
        raise ValueError("ETF frame length mismatch")
    return decode(frame[4:])


def _dec(r: _Reader, depth: int, max_depth: int):
    if depth > max_depth:
        raise ValueError("ETF term too deep")
    return _dec_tag(r, r.u8(), depth, max_depth)


def _dec_tag(r: _Reader, tag: int, depth: int, max_depth: int):
    if depth > max_depth:
        raise ValueError("ETF term too deep")
    if tag == NEW_FLOAT_EXT:
        return struct.unpack(">d", r.read(8))[0]
    if tag == SMALL_INTEGER_EXT:
        return r.u8()
    if tag == INTEGER_EXT:
        return struct.unpack(">i", r.read(4))[0]
    if tag == SMALL_BIG_EXT:
        n = r.u8()
        sign = r.u8()
        mag = int.from_bytes(r.read(n), "little")
        return -mag if sign else mag
    if tag == LARGE_BIG_EXT:
        n = r.u32()
        sign = r.u8()
        mag = int.from_bytes(r.read(n), "little")
        return -mag if sign else mag
    if tag == ATOM_EXT:
        return Atom(bytes(r.read(r.u16())).decode("latin-1"))
    if tag == SMALL_ATOM_EXT:
        return Atom(bytes(r.read(r.u8())).decode("latin-1"))
    if tag == ATOM_UTF8_EXT:
        return Atom(bytes(r.read(r.u16())).decode("utf-8"))
    if tag == SMALL_ATOM_UTF8_EXT:
        return Atom(bytes(r.read(r.u8())).decode("utf-8"))
    if tag == SMALL_TUPLE_EXT:
        n = r.u8()
        return tuple(_dec(r, depth + 1, max_depth) for _ in range(n))
    if tag == LARGE_TUPLE_EXT:
        n = r.u32()
        return tuple(_dec(r, depth + 1, max_depth) for _ in range(n))
    if tag == NIL_EXT:
        return []
    if tag == STRING_EXT:
        n = r.u16()
        return list(r.read(n))
    if tag == LIST_EXT:
        n = r.u32()
        items = [_dec(r, depth + 1, max_depth) for _ in range(n)]
        tail = _dec(r, depth + 1, max_depth)
        if not (isinstance(tail, list) and tail == []):
            raise ValueError("improper ETF list")
        return items
    if tag == BINARY_EXT:
        n = r.u32()
        return bytes(r.read(n))
    if tag == MAP_EXT:
        n = r.u32()
        out = {}
        try:
            for _ in range(n):
                key = _dec(r, depth + 1, max_depth)
                value = _dec(r, depth + 1, max_depth)
                out[key] = value
        except TypeError as exc:
            raise ValueError(f"unhashable ETF map key: {exc}") from exc
        return out
    raise ValueError(f"unsupported ETF tag {tag}")
