"""Smoke tests for wcs.py. Reuses the cached data/raw/wcs files when present;
runs the script for one small language to verify shape end-to-end."""

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "out" / "wcs" / "nafaanra.json"


def test_wcs_runs_and_writes_per_language_json():
    subprocess.run([sys.executable, str(ROOT / "src" / "wcs.py")], check=True)
    assert OUT.exists()

    data = json.loads(OUT.read_text())
    assert data["language"] == "Nafaanra"
    assert data["lang_nr"] == 77
    assert data["family"]
    assert data["country"]
    assert data["n_speakers"] > 0

    # Nafaanra is a small-inventory language: ~4 basic terms.
    assert 3 <= len(data["terms"]) <= 8

    # Every chip entry has the documented shape.
    assert len(data["chips"]) > 300  # 330 chips total in WCS, some may be empty
    sample_chip = next(iter(data["chips"].values()))
    assert set(sample_chip) == {"modal_term", "consensus", "n_speakers"}
    assert 0.0 <= sample_chip["consensus"] <= 1.0

    # Every term has a sRGB hex color.
    for term in data["terms"]:
        c = data["term_colors"][term]
        assert c.startswith("#") and len(c) == 7
        int(c[1:], 16)  # parses as hex
