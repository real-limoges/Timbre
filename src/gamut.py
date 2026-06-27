"""Gamut + chromaticity geometry for the §4 horseshoe.

Outputs `data/out/gamut.json` containing:

  - `spectral_locus`: CIE 1931 2-deg spectral locus vertices (xy chromaticity),
    one entry per nm from 380..780 (subsampled to ~70 vertices for the outline).
  - `gamuts`: triangle vertices in xy for sRGB, DCI-P3, Rec. 2020.
  - `white_points`: D65 (sRGB, Rec. 2020) and DCI-P3's native white (~6300 K).

Planckian locus is intentionally omitted; add it only if §4 actually engages with
color temperature. The most trivial product — kept as a script (not hand-baked)
so the source-of-truth is checked in alongside the other artifacts and so future
tweaks (1964 10-deg observer, alternative RGB primaries) are a one-line edit.

References
----------
  CIE (1931). Commission Internationale de l'Éclairage Proceedings.
  Recommendation ITU-R BT.709-6 (sRGB primaries; D65 white).
  SMPTE RP 431-2 (DCI-P3 primaries).
  Recommendation ITU-R BT.2020-2 (Rec. 2020 primaries).
"""

from __future__ import annotations

import json
from pathlib import Path

import colour
import numpy as np

OUT_PATH = Path(__file__).resolve().parent.parent / "data" / "out" / "gamut.json"

# Subsample the 380..780 nm locus to ~one vertex per ~5 nm for the outline.
# Full 1 nm resolution is overkill for an SVG path and bloats the JSON.
LOCUS_STEP_NM = 5
LOCUS_RANGE_NM = (380, 780)


def spectral_locus_xy() -> list[dict[str, float]]:
    """CIE 1931 2-deg spectral locus, sampled at LOCUS_STEP_NM intervals.

    Each vertex is the chromaticity (x, y) of a monochromatic stimulus at
    wavelength `wavelength`. Renderers close the horseshoe by connecting the
    last vertex back to the first via the line of purples.
    """
    cmfs = colour.MSDS_CMFS["CIE 1931 2 Degree Standard Observer"]
    lo, hi = LOCUS_RANGE_NM
    wavelengths = np.arange(lo, hi + 1, LOCUS_STEP_NM)
    xyz = cmfs.values[np.isin(cmfs.wavelengths, wavelengths)]
    xy = colour.XYZ_to_xy(xyz)
    return [
        {"wavelength": int(w), "x": float(x), "y": float(y)}
        for w, (x, y) in zip(wavelengths, xy)
    ]


def gamut_triangle(name: str) -> dict[str, list[float]]:
    """RGB primaries + white point in xy chromaticity, for the named gamut."""
    model = colour.RGB_COLOURSPACES[name]
    primaries = model.primaries  # shape (3, 2): rows R, G, B
    white = model.whitepoint
    return {
        "name": name,
        "primaries": {
            "R": [float(primaries[0, 0]), float(primaries[0, 1])],
            "G": [float(primaries[1, 0]), float(primaries[1, 1])],
            "B": [float(primaries[2, 0]), float(primaries[2, 1])],
        },
        "white": [float(white[0]), float(white[1])],
    }


def build() -> dict:
    return {
        "observer": "CIE 1931 2 Degree Standard Observer",
        "spectral_locus": spectral_locus_xy(),
        "gamuts": [
            gamut_triangle("sRGB"),
            gamut_triangle("DCI-P3"),
            gamut_triangle("ITU-R BT.2020"),
        ],
    }


def main() -> None:
    data = build()
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    with OUT_PATH.open("w") as f:
        json.dump(data, f, indent=2)
        f.write("\n")
    size = OUT_PATH.stat().st_size
    print(f"wrote {OUT_PATH.relative_to(OUT_PATH.parents[2])} ({size} bytes, "
          f"{len(data['spectral_locus'])} locus vertices, "
          f"{len(data['gamuts'])} gamuts)")


if __name__ == "__main__":
    main()
