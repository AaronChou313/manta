"""Exercise the shipped installer on each CI platform."""
import os
from pathlib import Path

from mihomo_web.core_install import install

binary = install(Path(os.environ["RUNNER_TEMP"]) / "core")
with open(os.environ["GITHUB_PATH"], "a", encoding="utf-8") as path:
    print(binary.parent, file=path)
