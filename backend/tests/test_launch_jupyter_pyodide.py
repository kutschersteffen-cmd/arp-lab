"""scripts/launch_jupyter.sh `pyodide_source`: where Tier B's Pyodide tarball comes from."""

import re
import subprocess
from pathlib import Path

SCRIPT = (Path(__file__).resolve().parents[2] / "scripts" / "launch_jupyter.sh").read_text()
FUNCS = "".join(re.search(rf"^{name}\(\) \{{.*?^\}}\n", SCRIPT, re.S | re.M).group(0)
                for name in ("setting", "pyodide_source"))


def source(tmp_path, env_value="", dotenv=""):
    root = tmp_path / "root"
    (root / "backend").mkdir(parents=True, exist_ok=True)
    (root / "backend" / ".env").write_text(dotenv)
    script = f'root={root}; home={tmp_path / "home"}; {FUNCS}\nARP_PYODIDE_SOURCE={env_value!r}; pyodide_source'
    return subprocess.run(["bash", "-c", script], capture_output=True, text=True, check=True).stdout


def test_a_set_source_wins_over_the_home_folder(tmp_path):
    (tmp_path / "home" / "pyodide").mkdir(parents=True)
    (tmp_path / "home" / "pyodide" / "pyodide-0.29.3-arp.tar.bz2").write_bytes(b"x")
    assert source(tmp_path, env_value="/mirror/pyodide.tar.bz2") == "/mirror/pyodide.tar.bz2"
    assert source(tmp_path, dotenv="ARP_PYODIDE_SOURCE=/from/env\n") == "/from/env"


def test_unset_source_takes_the_tarball_the_demo_pack_left_in_home(tmp_path):
    (tmp_path / "home" / "pyodide").mkdir(parents=True)
    lean = tmp_path / "home" / "pyodide" / "pyodide-0.29.3-arp.tar.bz2"
    lean.write_bytes(b"x")
    assert source(tmp_path) == str(lean)


def test_unset_source_and_no_tarball_is_empty(tmp_path):
    assert source(tmp_path) == ""
