import platform
from pathlib import Path
import subprocess
import sys

osname = platform.system().lower()
arch = "arm64" if platform.machine().lower() in ("arm64", "aarch64") else "amd64"
name = f"manta-{osname}-{arch}"
subprocess.run([sys.executable, "-m", "PyInstaller", "--clean", "--onefile", "--noconfirm",
                "--log-level", "WARN", "--name", name, "--collect-data", "mihomo_web",
                "--collect-submodules", "uvicorn", "bundle.py"], check=True)
exe = Path("dist") / (name + (".exe" if osname == "windows" else ""))
subprocess.run([str(exe), "--help"], check=True)
