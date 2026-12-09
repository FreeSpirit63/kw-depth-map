# KWDepthmapStudio — Creator and owner: Arthur Robert Schmitt.
from pathlib import Path
import subprocess
import sys


app = Path(__file__).resolve().parent
gpu = app / "runtime" / "depthstudio-gpu"
ready = gpu / "ready"
if not ready.exists():
    gpu.mkdir(exist_ok=True)
    subprocess.run(
        [
            sys.executable, "-I", "-m", "pip", "--isolated", "install",
            "--disable-pip-version-check", "--no-deps", "--upgrade",
            "--target", str(gpu), "torch==2.8.0+cu128",
            "--index-url", "https://download.pytorch.org/whl/cu128",
        ],
        check=True,
    )
    subprocess.run(
        [
            sys.executable, "-I", "-c",
            "import sys; sys.path.insert(0, sys.argv[1]); import torch; "
            "torch.ones(1, device='cuda').item()",
            str(gpu),
        ],
        check=True,
    )
    ready.touch()
