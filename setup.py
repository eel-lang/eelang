"""Copy the BEAM runtime sources into the package build tree."""

import shutil
from pathlib import Path

from setuptools import setup
from setuptools.command.build_py import build_py


class RuntimeBuildPy(build_py):
    def run(self):
        super().run()
        src_dir = Path(__file__).resolve().parent / "eel_rt" / "src"
        dst_dir = Path(self.build_lib) / "eel" / "runtime"
        dst_dir.mkdir(parents=True, exist_ok=True)
        for name in ("eel_rt.erl", "eel_rt.app.src"):
            shutil.copyfile(src_dir / name, dst_dir / name)

    def get_outputs(self, include_bytecode=0):
        outputs = list(super().get_outputs(include_bytecode))
        dst_dir = Path(self.build_lib) / "eel" / "runtime"
        for name in ("eel_rt.erl", "eel_rt.app.src"):
            p = str(dst_dir / name)
            if p not in outputs:
                outputs.append(p)
        return outputs


setup(cmdclass={"build_py": RuntimeBuildPy})
