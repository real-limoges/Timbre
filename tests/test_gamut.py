"""Smoke tests for gamut.py. Cheap shape/sanity checks, no fixture data."""

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "out" / "gamut.json"


def test_gamut_runs_and_writes_json():
    subprocess.run([sys.executable, str(ROOT / "src" / "gamut.py")], check=True)
    assert OUT.exists()
    data = json.loads(OUT.read_text())

    assert data["observer"].startswith("CIE 1931")

    locus = data["spectral_locus"]
    assert 60 <= len(locus) <= 90, f"unexpected locus vertex count: {len(locus)}"
    assert locus[0]["wavelength"] == 380
    assert locus[-1]["wavelength"] == 780
    for v in locus:
        assert 0.0 <= v["x"] <= 1.0
        assert 0.0 <= v["y"] <= 1.0

    names = {g["name"] for g in data["gamuts"]}
    assert {"sRGB", "DCI-P3", "ITU-R BT.2020"} <= names

    srgb = next(g for g in data["gamuts"] if g["name"] == "sRGB")
    # sRGB red primary is at roughly (0.64, 0.33).
    assert abs(srgb["primaries"]["R"][0] - 0.64) < 0.01
    assert abs(srgb["primaries"]["R"][1] - 0.33) < 0.01
