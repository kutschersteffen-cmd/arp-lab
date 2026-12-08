"""e2e_stack.sh needs deno for the sandbox's Tier B (spec hardened-execution-sandbox AC-52)."""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "e2e_stack.sh"


def test_up_without_deno_exits_1_and_says_why(tmp_path):  # AC-52
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for tool in ("bash", "dirname", "mkdir", "grep", "cat", "tail", "realpath"):  # everything but deno
        (bin_dir / tool).symlink_to(shutil.which(tool))
    res = subprocess.run(["bash", str(SCRIPT), "up"], env={"PATH": str(bin_dir), "TMPDIR": str(tmp_path)},
                         capture_output=True, text=True, timeout=60)
    assert res.returncode == 1
    assert "deno 2.x is required for the sandbox (ARP_SANDBOX_BACKEND=deno)" in res.stderr
