import io
import pathlib
import sys

import pytest

from eel.__main__ import _ends_with_colon, _has_open_tokens, _read_shell_block


def _fake_input(lines):
    it = iter(lines)
    prompts = []
    def read_line(prompt):
        prompts.append(prompt)
        try:
            item = next(it)
        except StopIteration:
            raise EOFError
        if isinstance(item, BaseException):
            raise item
        return item
    read_line.prompts = prompts
    return read_line


def test_plain_expression_runs_immediately_without_extra_enter():
    rl = _fake_input(["1 + 1", "2 + 2"])
    block, eof = _read_shell_block(rl)
    assert (block, eof) == ("1 + 1", False)
    assert rl.prompts == ["eel> "]  # no "... " prompt for a plain line


def test_open_bracket_and_colon_read_continuation_until_blank_line():
    # Dict with a colon inside closed brackets does NOT trigger continuation.
    assert not _ends_with_colon('{"a": 1}')
    assert not _has_open_tokens('{"a": 1}')

    rl = _fake_input(["def f(x):", "    if x:", "        1", "", "x"])
    block, eof = _read_shell_block(rl)
    assert block == "def f(x):\n    if x:\n        1"
    assert eof is False
    assert rl.prompts[0] == "eel> " and all(p == "... " for p in rl.prompts[1:])

    rl2 = _fake_input(['f = [1,', "2]", ""])
    # needs_cont True at start (open bracket) -> reads continuation lines until blank:
    # note "2]" closes bracket; our rule still reads until blank line per spec.
    block2, eof2 = _read_shell_block(rl2)
    assert block2 == "f = [1,\n2]"
    assert rl2.prompts == ["eel> ", "... ", "... "]


def test_eof_with_buffer_runs_block_then_ends():
    rl = _fake_input(["if True:", "    1"])  # EOF (StopIteration) right after continuation
    block, eof = _read_shell_block(rl)
    assert block == "if True:\n    1" and eof is True
    rl_empty = _fake_input([])
    assert _read_shell_block(rl_empty) == (None, True)


def test_keyboard_interrupt_resets_to_fresh_top_level_prompt(capsys):
    rl = _fake_input(["if True:", KeyboardInterrupt(), "1 + 2"])
    block, eof = _read_shell_block(rl)
    assert (block, eof) == ("1 + 2", False)
    assert "interrupted" in capsys.readouterr().err


@pytest.mark.skipif(sys.platform == "win32", reason="shell e2e gates on Linux (Windows CI is informational)")
def test_real_shell_multiline_block_and_recovery():
    import subprocess
    shell_lines = [
        "x = 40",
        "def f(a):",
        "    b = a + 1",
        "    b * 2",
        "",
        "f(x)",
        "1 / 0",
        "x + 2",
        "exit",
    ]
    stdin_text = "\n".join(shell_lines) + "\n"
    proc = subprocess.Popen(
        [sys.executable, "-m", "eel", "shell"],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        text=True, encoding="utf-8",
    )
    try:
        out, err = proc.communicate(input=stdin_text, timeout=120)
    except subprocess.TimeoutExpired:
        proc.kill()
        out, err = proc.communicate(timeout=5)
        raise AssertionError(f"eel shell hung: out={out!r} err={err!r}")
    assert proc.returncode == 0, (proc.returncode, out, err)
    clean_out = out.replace("eel> ", "").replace("... ", "").replace("\r\n", "\n")
    out_lines = [ln.strip() for ln in clean_out.splitlines()]
    assert "82" in out_lines, out
    assert "42" in out_lines, out
    assert "badarith" in err, err


def test_install_kernel_without_jupyter_deps_prints_one_clean_line(monkeypatch, capsys):
    from eel.__main__ import main
    monkeypatch.setitem(sys.modules, "jupyter_core", None)
    monkeypatch.setitem(sys.modules, "jupyter_core.paths", None)
    rc = main(["install-kernel"])
    assert rc != 0
    err = capsys.readouterr().err
    lines = [ln for ln in err.splitlines() if ln.strip()]
    assert len(lines) == 1, lines
    assert 'pip install "eelang[notebook]"' in lines[0]
    assert "Traceback" not in err


def test_kernel_main_without_ipykernel_exits_cleanly(monkeypatch, capsys):
    import pytest
    from eel.kernel import main as kmain
    monkeypatch.setitem(sys.modules, "ipykernel", None)
    monkeypatch.setitem(sys.modules, "ipykernel.kernelapp", None)
    with pytest.raises(SystemExit) as ei:
        kmain()
    assert ei.value.code != 0
    err = capsys.readouterr().err
    lines = [ln for ln in err.splitlines() if ln.strip()]
    assert len(lines) == 1 and 'pip install "eelang[notebook]"' in lines[0]
    assert "Traceback" not in err
