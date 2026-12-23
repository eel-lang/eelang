from __future__ import annotations

import os
import pathlib

from eel import toolchain


def test_erlang_bin_glob_pattern_finds_erl29_without_not_implemented(monkeypatch):
    suffix = ".exe" if os.name == "nt" else ""
    monkeypatch.setattr("eel.toolchain.shutil.which", lambda name: None)
    monkeypatch.setattr(
        toolchain, "_ERLANG_DIRS",
        ["C:/Program Files/Erlang OTP", "C:/Program Files/erl*"],
    )

    def fake_glob(pattern):
        if pattern == "C:/Program Files/erl*":
            return ["C:/Program Files/erl29"]
        return []

    monkeypatch.setattr("eel.toolchain.glob.glob", fake_glob)
    allowed = {
        "C:/Program Files/erl29/bin/escript" + suffix,
        "C:/Program Files/erl29/bin/erl" + suffix,
    }

    def fake_exists(p):
        return str(p).replace("\\", "/") in allowed

    monkeypatch.setattr(pathlib.Path, "exists", fake_exists)
    res = toolchain.erlang_bin()
    assert res is not None
    assert pathlib.Path(res).name == "bin"
    assert pathlib.Path(res).parent.name == "erl29"


def test_erlang_bin_tilde_patterns_expanduser(monkeypatch):
    patterns = ["~/.asdf/installs/erlang/29.0", "~/scoop/apps/erlang/current"]
    monkeypatch.setattr("eel.toolchain.shutil.which", lambda name: None)
    monkeypatch.setattr(toolchain, "_ERLANG_DIRS", patterns)
    seen_globs = []

    def fake_glob(pattern):
        seen_globs.append(pattern)
        return []

    monkeypatch.setattr("eel.toolchain.glob.glob", fake_glob)
    monkeypatch.setattr(pathlib.Path, "exists", lambda p: False)
    assert toolchain.erlang_bin() is None
    expected = [os.path.expanduser(p) for p in patterns]
    assert seen_globs == expected
    assert all("~" not in s for s in seen_globs)
