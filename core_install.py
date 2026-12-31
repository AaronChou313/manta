"""Optional user-local installation of pinned upstream Mihomo releases."""
import gzip
import hashlib
import io
from pathlib import Path
import platform
import shutil
import tempfile
import urllib.request
import zipfile

VERSION = "v1.19.36"
DIGESTS = {
    "darwin-amd64-compatible": "36cd7990fe964a73fc17d0cfa7faf95e29e2d4cdfbd7c810bdb395f3e34c3f63",
    "darwin-arm64": "49ef7ee8877093f645c1c3b233af7846411591fca2c02c95e9626ae558536acb",
    "linux-amd64-compatible": "fd5dffb1d8b3a9428fc63b42dc31c7620165cb46a76e0fe313eb1d41ef4d0f69",
    "linux-arm64": "8ded8c0519e8c10cecdc0e41f1317e798c47947f7337c91a562600ab3ce60925",
    "windows-amd64-compatible": "db4f54de11ebc2e8dcfeb1fe5bee722a4cdcafe66c5f79fc652a55ad98911609",
    "windows-arm64": "814bfafc43d5d5ddc51b7cf9d8c97f8a083a84b8ba9aab1a002d6ca4a69a96ed",
}


def install(home):
    machine = platform.machine().lower()
    arch = {"amd64": "amd64-compatible", "x86_64": "amd64-compatible",
            "arm64": "arm64", "aarch64": "arm64"}.get(machine)
    target = f"{platform.system().lower()}-{arch}"
    if target not in DIGESTS:
        raise ValueError("Unsupported platform. Use --binary PATH")
    win = target.startswith("windows-")
    asset = f"mihomo-{target}-{VERSION}." + ("zip" if win else "gz")
    url = f"https://github.com/MetaCubeX/mihomo/releases/download/{VERSION}/{asset}"
    with urllib.request.urlopen(url, timeout=90) as response:
        data = response.read(64 * 1024 * 1024)
    if hashlib.sha256(data).hexdigest() != DIGESTS[target]:
        raise ValueError("Mihomo download failed SHA-256 verification")
    dest = private_binary(home)
    dest.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        staged = Path(tmp) / dest.name
        if win:
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                exe, = [n for n in archive.namelist() if n.lower().endswith(".exe")]
                staged.write_bytes(archive.read(exe))
        else:
            with gzip.GzipFile(fileobj=io.BytesIO(data)) as src, staged.open("wb") as out:
                shutil.copyfileobj(src, out)
        staged.chmod(0o700)
        staged.replace(dest)
    return dest


def private_binary(home):
    return home / "bin" / ("mihomo.exe" if platform.system() == "Windows" else "mihomo")
