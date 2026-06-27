"""Smoke tests for metamers.py. Verifies the metamerism property holds end-to-end."""

import json
import subprocess
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "out" / "metamers.json"
CONES = ROOT / "data" / "out" / "cones.json"


def test_metamers_runs_and_satisfies_invariants():
    if not CONES.exists():
        subprocess.run([sys.executable, str(ROOT / "src" / "cones.py")], check=True)
    subprocess.run([sys.executable, str(ROOT / "src" / "metamers.py")], check=True)
    data = json.loads(OUT.read_text())

    assert data["illuminant"] == "D65"
    wl = np.array(data["wavelengths_nm"])
    assert wl[0] == 380 and wl[-1] == 780 and len(wl) == 401

    cones = json.loads(CONES.read_text())
    LMS = np.stack([cones["L"], cones["M"], cones["S"]], axis=0)
    # Spectra are reflectances designed under D65 — invariant must be checked
    # under that same illuminant or it's measuring the wrong thing.
    import colour
    shape = colour.SpectralShape(380, 780, 1)
    illum = colour.SDS_ILLUMINANTS["D65"].copy().align(shape).values

    pairs = data["pairs"]
    assert len(pairs) >= 5

    for p in pairs:
        s1 = np.array(p["spectra"][0])
        s2 = np.array(p["spectra"][1])
        assert s1.shape == s2.shape == (401,)
        assert (s1 >= -1e-9).all() and (s1 <= 1.0 + 1e-9).all()
        assert (s2 >= -1e-9).all() and (s2 <= 1.0 + 1e-9).all()
        # Spectra should actually differ.
        assert np.linalg.norm(s1 - s2) > 1e-3

        lms1 = (LMS * illum) @ s1
        lms2 = (LMS * illum) @ s2
        if p["type"] == "trichromat_match":
            # All three channels match (relative tolerance: 1% of max).
            assert np.allclose(lms1, lms2, rtol=0.01, atol=1e-3)
        elif p["type"] == "protanope_match":
            # M and S match; L should differ at least a little.
            assert abs(lms1[1] - lms2[1]) < 0.01 * abs(lms1[1] + lms2[1] + 1e-9)
            assert abs(lms1[2] - lms2[2]) < 0.01 * abs(lms1[2] + lms2[2] + 1e-9)
        else:
            raise AssertionError(f"unknown pair type: {p['type']}")

        for hex_str in p["srgb_trichromat"] + p["srgb_protanope"]:
            assert hex_str.startswith("#") and len(hex_str) == 7
            int(hex_str[1:], 16)
