import pathlib

import pytest


ROOT = pathlib.Path(__file__).resolve().parent.parent


@pytest.fixture(scope="session", autouse=True)
def _no_new_run_artifacts_in_repo_root():
    patterns = ("eel-run-*", "pytest-of-*", "eel-cells-*")
    before_dirs = {
        p.name for pat in patterns for p in ROOT.glob(pat) if p.is_dir()
    }
    crash = ROOT / "erl_crash.dump"
    crash_sig = (crash.stat().st_size, crash.stat().st_mtime_ns) if crash.exists() else None
    yield
    after_dirs = {
        p.name for pat in patterns for p in ROOT.glob(pat) if p.is_dir()
    }
    created = sorted(after_dirs - before_dirs)
    assert not created, f"tests left temp directories in project root: {created}"
    after_sig = (crash.stat().st_size, crash.stat().st_mtime_ns) if crash.exists() else None
    assert after_sig == crash_sig, "tests wrote erl_crash.dump in project root"
