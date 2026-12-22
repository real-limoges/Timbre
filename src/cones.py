"""Stockman & Sharpe 2-deg cone fundamentals for the §2 / §6 protanope toggle.

Outputs `data/out/cones.json` with three flat 401-element arrays (L, M, S) plus
the wavelength axis. Energy-linear units, normalized so the peak of each curve
is 1.0. Wavelengths span 380..780 nm at 1 nm steps.

The table comes from colour-science, which bundles CVRL's `linss2_10e_1.csv`
with the same values, so the build needs no network and nothing is
redistributed here. The committed `cones.json` pins the values: a
colour-science release that changed them would show up as a diff.

The CVRL table covers 390..830 nm; we zero-pad 380..389 (where response is
below the published precision anyway, < 4e-4 of peak at 390 nm) and truncate
at 780 to land on the 380..780 axis the rest of the pipeline uses. CVRL leaves
the S-cone column blank above ~615 nm; colour-science stores those as 0.0.

References
----------
  Stockman, A., Sharpe, L. T. (2000). The spectral sensitivities of the
    middle- and long-wavelength-sensitive cones derived from measurements
    in observers of known genotype. Vision Research, 40, 1711-1737.
  CVRL database: https://www.cvrl.org/cones.htm
"""

from __future__ import annotations

import json
from pathlib import Path

import colour

ROOT = Path(__file__).resolve().parent.parent
OUT_PATH = ROOT / "data" / "out" / "cones.json"

DATASET = "Stockman & Sharpe 2 Degree Cone Fundamentals"

WL_LO, WL_HI = 380, 780
EXPECTED_N = WL_HI - WL_LO + 1  # 401


def cone_table() -> tuple[list[int], list[float], list[float], list[float]]:
    """L, M, S on the 380..780 axis; wavelengths outside the table get 0.0."""
    cmfs = colour.MSDS_CMFS[DATASET]
    table = {
        int(w): (float(lms[0]), float(lms[1]), float(lms[2]))
        for w, lms in zip(cmfs.wavelengths, cmfs.values)
    }
    wl = list(range(WL_LO, WL_HI + 1))
    rows = [table.get(w, (0.0, 0.0, 0.0)) for w in wl]
    return (
        wl,
        [row[0] for row in rows],
        [row[1] for row in rows],
        [row[2] for row in rows],
    )


def main() -> None:
    wl, L, M, S = cone_table()

    if len(wl) != EXPECTED_N:
        raise ValueError(f"expected {EXPECTED_N} rows, got {len(wl)}")
    # CVRL's "10e" file is already peak-normalized, but verify rather than trust.
    for name, vals in (("L", L), ("M", M), ("S", S)):
        peak = max(vals)
        if abs(peak - 1.0) > 1e-3:
            raise ValueError(f"{name}-cone peak is {peak}, expected ~1.0")

    data = {
        "observer": "Stockman & Sharpe 2-deg cone fundamentals (2000)",
        "units": "energy-linear, peak-normalized to 1.0",
        "source": f"CVRL linss2_10e_1, via colour-science ({DATASET})",
        "step_nm": 1,
        "wavelengths_nm": wl,
        "L": L,
        "M": M,
        "S": S,
    }
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    with OUT_PATH.open("w") as f:
        json.dump(data, f, indent=2)
        f.write("\n")
    size = OUT_PATH.stat().st_size
    print(f"wrote {OUT_PATH.relative_to(ROOT)} ({size} bytes, {len(wl)} samples)")


if __name__ == "__main__":
    main()
