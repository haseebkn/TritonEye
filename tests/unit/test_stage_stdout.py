"""Only the stage payload may reach stdout, including on a fresh install."""

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

from agents.artifacts import REPO_ROOT


def test_first_run_noise_goes_to_stderr(tmp_path: Path) -> None:
    weights = tmp_path / "weights.pt"
    weights.write_bytes(b"test")
    (tmp_path / "ultralytics.py").write_text(
        "print('creating settings')\n"
        "class YOLO:\n"
        "    names = {0: 'ship'}\n"
        "    def __init__(self, path): print('loading weights')\n",
        encoding="utf-8",
    )
    code = """
import sys
from agents.inference import inference_agent as stage
assert 'ultralytics' not in sys.modules
def run():
    stage.load_yolo_model(sys.argv[1], {})
    return {"ok": True}
stage._run = run
stage.main()
"""
    result = subprocess.run(
        [sys.executable, "-c", code, str(tmp_path)],
        cwd=REPO_ROOT,
        env={
            **os.environ,
            "PYTHONPATH": str(tmp_path) + os.pathsep + os.getenv("PYTHONPATH", ""),
            "YOLO_CONFIG_DIR": str(tmp_path / "settings"),
            "YOLO_WEIGHTS": str(weights),
            "YOLO_WEIGHTS_SHA256": hashlib.sha256(weights.read_bytes()).hexdigest(),
        },
        capture_output=True,
        text=True,
        check=True,
    )
    assert json.loads(result.stdout) == {"ok": True}
    assert "creating settings" in result.stderr
    assert "loading weights" in result.stderr
