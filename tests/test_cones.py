"""Smoke tests for cones.py. Verifies shape and the textbook peak wavelengths."""

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "out" / "cones.json"


def test_cones_runs_and_writes_json():
    subprocess.run([sys.executable, str(ROOT / "src" / "cones.py")], check=True)
    data = json.loads(OUT.read_text())

    wl = data["wavelengths_nm"]
    assert wl[0] == 380 and wl[-1] == 780 and len(wl) == 401
    for ch in ("L", "M", "S"):
        assert len(data[ch]) == 401
        assert max(data[ch]) > 0.99  # peak-normalized

    # Stockman & Sharpe peaks: L≈570, M≈543, S≈442 nm.
    def peak_wl(name: str) -> int:
        vals = data[name]
        return wl[vals.index(max(vals))]

    assert abs(peak_wl("L") - 570) <= 2
    assert abs(peak_wl("M") - 543) <= 2
    assert abs(peak_wl("S") - 442) <= 2

    # Padded region must be exactly zero.
    assert data["L"][0] == 0.0
    assert data["M"][0] == 0.0
    assert data["S"][0] == 0.0
