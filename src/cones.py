"""Stockman & Sharpe 2-deg cone fundamentals for the §2 / §6 protanope toggle.

Outputs `data/out/cones.json` with three flat 401-element arrays (L, M, S) plus
the wavelength axis. Energy-linear units, normalized so the peak of each curve
is 1.0. Wavelengths span 380..780 nm at 1 nm steps.

We download from CVRL fresh on each run (cached in `data/raw/`, gitignored)
rather than redistributing the source. The CVRL file covers 390..830 nm; we
zero-pad 380..389 (where response is below the published precision anyway —
< 4e-4 of peak at 390 nm) and truncate at 780 to land on the 380..780 axis the
rest of the pipeline uses. The S-cone column is blank in the upstream CSV above
~615 nm because the response is below floating-point representation in the
published precision; we coerce blanks to 0.0, matching standard practice.

References
----------
  Stockman, A., Sharpe, L. T. (2000). The spectral sensitivities of the
    middle- and long-wavelength-sensitive cones derived from measurements
    in observers of known genotype. Vision Research, 40, 1711-1737.
  CVRL database: http://www.cvrl.org/cones.htm
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
RAW_PATH = ROOT / "data" / "raw" / "linss2_10e_1.csv"
OUT_PATH = ROOT / "data" / "out" / "cones.json"

# 2-deg, energy-linear ("linss"), 1 nm step ("_1"). The "10e" suffix is CVRL's
# convention for the peak-normalized variant printed at 10-digit precision.
SOURCE_URL = "https://www.cvrl.org/database/data/cones/linss2_10e_1.csv"
SOURCE_SHA256 = "98459f0a176a694f9421156020a77a63d7d337df47fc7f0e34c797b913548516"

WL_LO, WL_HI = 380, 780
EXPECTED_N = WL_HI - WL_LO + 1  # 401


class ChecksumMismatch(Exception):
    pass


def verified(content: bytes, source: str) -> bytes:
    digest = hashlib.sha256(content).hexdigest()
    if digest != SOURCE_SHA256:
        raise ChecksumMismatch(f"{source}: sha256 {digest}, expected {SOURCE_SHA256}")
    return content


def fetch_csv() -> str:
    if RAW_PATH.exists():
        return verified(RAW_PATH.read_bytes(), str(RAW_PATH)).decode()
    resp = requests.get(SOURCE_URL, timeout=30)
    resp.raise_for_status()
    content = verified(resp.content, SOURCE_URL)
    RAW_PATH.parent.mkdir(parents=True, exist_ok=True)
    RAW_PATH.write_bytes(content)
    return content.decode()


def parse(text: str) -> tuple[list[int], list[float], list[float], list[float]]:
    """Parse CVRL CSV → arrays on the 380..780 axis, zero-padding gaps.

    Blank S values (above ~615 nm in the upstream file) become 0.0.
    Wavelengths outside CVRL's 390..830 range get 0.0 in all channels.
    """
    raw: dict[int, tuple[float, float, float]] = {}
    reader = csv.reader(io.StringIO(text))
    for row in reader:
        if not row or not row[0].strip():
            continue
        try:
            w = int(float(row[0]))
        except ValueError:
            continue
        long = float(row[1]) if row[1].strip() else 0.0
        medium = float(row[2]) if row[2].strip() else 0.0
        s_raw = row[3].strip() if len(row) > 3 else ""
        short = float(s_raw) if s_raw else 0.0
        raw[w] = (long, medium, short)

    wl: list[int] = []
    L: list[float] = []
    M: list[float] = []
    S: list[float] = []
    for w in range(WL_LO, WL_HI + 1):
        long, medium, short = raw.get(w, (0.0, 0.0, 0.0))
        wl.append(w)
        L.append(long)
        M.append(medium)
        S.append(short)
    return wl, L, M, S


def main() -> None:
    text = fetch_csv()
    wl, L, M, S = parse(text)

    if len(wl) != EXPECTED_N:
        raise ValueError(f"expected {EXPECTED_N} rows, got {len(wl)}")
    if wl[0] != WL_LO or wl[-1] != WL_HI:
        raise ValueError(f"unexpected wavelength range: {wl[0]}..{wl[-1]}")
    # CVRL's "10e" file is already peak-normalized, but verify rather than trust.
    for name, vals in (("L", L), ("M", M), ("S", S)):
        peak = max(vals)
        if abs(peak - 1.0) > 1e-3:
            raise ValueError(f"{name}-cone peak is {peak}, expected ~1.0")

    data = {
        "observer": "Stockman & Sharpe 2-deg cone fundamentals (2000)",
        "units": "energy-linear, peak-normalized to 1.0",
        "source": SOURCE_URL,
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
