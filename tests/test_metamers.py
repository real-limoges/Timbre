"""Smoke tests for metamers.py. Verifies the metamerism property holds end-to-end."""

import json
import subprocess
import sys
from pathlib import Path

import colour
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "out" / "metamers.json"
CONES = ROOT / "data" / "out" / "cones.json"


def delta_e(hex1: str, hex2: str) -> float:
    """CIEDE2000 between two sRGB hex colors."""
    def lab(hex_str: str) -> np.ndarray:
        rgb = np.array([int(hex_str[i:i + 2], 16) for i in (1, 3, 5)]) / 255
        return colour.XYZ_to_Lab(colour.sRGB_to_XYZ(rgb))
    return float(colour.delta_E(lab(hex1), lab(hex2), method="CIE 2000"))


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
            assert p["srgb_trichromat"][0] == p["srgb_trichromat"][1], p["id"]
            assert p["srgb_protanope"][0] == p["srgb_protanope"][1], p["id"]
        elif p["type"] == "protanope_match":
            assert abs(lms1[1] - lms2[1]) < 0.01 * abs(lms1[1] + lms2[1] + 1e-9)
            assert abs(lms1[2] - lms2[2]) < 0.01 * abs(lms1[2] + lms2[2] + 1e-9)
            assert abs(lms1[0] - lms2[0]) > 0.1 * abs(lms1[0] + lms2[0]), p["id"]
            trichromat_gap = delta_e(*p["srgb_trichromat"])
            protanope_gap = delta_e(*p["srgb_protanope"])
            assert trichromat_gap > 20, (p["id"], trichromat_gap)
            assert protanope_gap < 5, (p["id"], protanope_gap)
        else:
            raise AssertionError(f"unknown pair type: {p['type']}")

        for hex_str in p["srgb_trichromat"] + p["srgb_protanope"]:
            assert hex_str.startswith("#") and len(hex_str) == 7
            int(hex_str[1:], 16)
