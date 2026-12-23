"""EUnit tables and cross-language checks for the runtime (`eel_rt/src/eel_rt.erl`)."""

from __future__ import annotations

import itertools
import os
import pathlib
import subprocess

import pytest

from eel.toolchain import erlang_bin, find_erl

ROOT = pathlib.Path(__file__).resolve().parent.parent
RUNTIME = ROOT / "eel_rt" / "src" / "eel_rt.erl"
EUNIT = pathlib.Path(__file__).parent / "runtime" / "eel_rt_tests.erl"

ERL = find_erl()
ERLC = (
    str(erlang_bin() / ("erlc.exe" if os.name == "nt" else "erlc"))
    if erlang_bin()
    else None
)

needs_erlc = pytest.mark.skipif(
    not (ERL and ERLC and pathlib.Path(ERLC).exists()),
    reason="erl and erlc are not found",
)


@needs_erlc
def test_runtime_unit_tables(tmp_path):
    for source in (RUNTIME, EUNIT):
        subprocess.run(
            [ERLC, "-o", str(tmp_path), "-pa", str(tmp_path), str(source)],
            check=True, capture_output=True, text=True,
        )
    out = subprocess.run(
        [ERL, "-noshell", "-pa", str(tmp_path), "-eval",
         "case eunit:test(eel_rt_tests, []) of ok -> halt(0); _ -> halt(1) end."],
        capture_output=True, text=True, cwd=str(tmp_path),
    )
    assert out.returncode == 0, out.stdout + out.stderr


@needs_erlc
def test_atom_spellings_decode_back_to_the_atom(tmp_path):
    """`repr_atom/1` re-spells a snake_case atom as a capitalized Eel name.

    The runtime carries its own copy of the snake_case rule (`snake_case_chars/1`) and
    trusts it to accept only a spelling that decodes back to the atom.  This pins that
    copy to the compiler's rule (`frontend.snake_case`): over a corpus of names, every
    spelling the runtime chooses must be an Eel name that snake_case turns back into
    the very atom.
    """
    from eel.frontend import snake_case

    subprocess.run(
        [ERLC, "-o", str(tmp_path), str(RUNTIME)],
        check=True, capture_output=True, text=True,
    )
    words = [
        "a", "b", "ab", "a1", "x2", "ok", "my", "err", "http", "server", "io", "error",
        "id", "db", "xml", "url", "ipv", "v6", "user", "name", "привет", "мир",
    ]
    names = set()
    for size in (1, 2, 3):
        for combination in itertools.product(words, repeat=size):
            capitalized = "".join(w[:1].upper() + w[1:] for w in combination)
            if not capitalized[0].isalpha():
                continue
            names.add(capitalized)
            names.add("_".join(w.upper() for w in combination))
    names.update({"A__B", "A_B", "HTTP__Server", "AB__CD", "MY_CONST"})
    atoms = sorted({snake_case(name) for name in names})
    assert len(atoms) > 1000

    atoms_file = tmp_path / "atoms.txt"
    # newline="\n": the Erlang reader splits on LF only, so Windows' CRLF would leave
    # a stray "\r" in every atom name and every spelling in the corpus.
    atoms_file.write_text(
        "".join(atom + "\n" for atom in atoms), encoding="utf-8", newline="\n"
    )
    spellings_file = tmp_path / "spellings.txt"
    script = (
        '{ok, Bin} = file:read_file("' + atoms_file.as_posix() + '"), '
        "Lines = binary:split(Bin, <<\"\\n\">>, [global, trim_all]), "
        "ok = file:write_file(\"" + spellings_file.as_posix() + "\", "
        "[[eel_rt:repr(binary_to_atom(L, utf8)), $\\n] || <<L/binary>> <- Lines]), "
        "halt()."
    )
    out = subprocess.run(
        [ERL, "-noshell", "-pa", str(tmp_path), "-eval", script],
        capture_output=True, text=True,
    )
    assert out.returncode == 0, out.stdout + out.stderr
    spellings = spellings_file.read_text(encoding="utf-8", newline="\n").split("\n")
    assert spellings[-1] == ""
    assert len(spellings) - 1 == len(atoms)

    # an atom without an Eel spelling is shown in Erlang syntax, never as a wrong name
    wrong = [
        (atom, spelling)
        for atom, spelling in zip(atoms, spellings)
        if not (
            (spelling[:1].isupper() and snake_case(spelling) == atom)
            or spelling == atom or (spelling.startswith("'") and spelling.endswith("'"))
        )
    ]
    assert wrong == []
    # the documented shapes: CamelCase, a kept underscore, a non-ASCII atom
    assert spellings[atoms.index("http_server")] == "HttpServer"
    assert spellings[atoms.index("my_error")] == "MyError"
    assert spellings[atoms.index("a_b")] == "A_B"
    assert spellings[atoms.index("привет_мир")] == "Привет_Мир"


def test_a_double_underscore_repr_roundtrip(tmp_path):
    assert __import__("eel.frontend", fromlist=["snake_case"]).snake_case("A__B") == "a__b"
    subprocess.run([ERLC, "-o", str(tmp_path), str(RUNTIME)], check=True, capture_output=True)
    out = subprocess.run(
        [ERL, "-noshell", "-pa", str(tmp_path), "-eval", "io:format(~ts, [eel_rt:repr('a__b')]), halt(0).".replace("~ts", '"~ts~n"')],
        cwd=str(tmp_path), capture_output=True, text=True,
    )
    assert out.stdout.strip() == "A__B"
