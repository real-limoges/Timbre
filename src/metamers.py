"""Curated metamer pairs for the §3 splash.

Two flavors:

  - `trichromat_match`: distinct spectra that produce identical (L, M, S) cone
    activations under D65. They look the same to a trichromat (and incidentally
    to a protanope, since matching L,M,S forces matching M,S). Classical
    metamerism — "two physical lights, one perceived color".
  - `protanope_match`: distinct spectra that produce identical (M, S) but
    different L. They look the same to a protanope and different to a
    trichromat — "confusion colors", the §3 punchline.

Note: a "trichromat-match-but-protanope-differ" direction is mathematically
impossible. Matching all of L, M, S necessarily matches the (M, S) projection
the protanope sees. The chapter-plan phrasing "or vice versa" should be read
as "the other meaningful direction", which is `protanope_match`. We surface
this in code so the chapter doesn't quietly assume both directions exist.

Method
------
1. Build a basis of 15 Gaussian bumps over 380..780 nm (σ=30 nm). 15 DOF,
   3 trichromat constraints → 12-dim null space (Type A); 2 protanope
   constraints → 13-dim (Type B). Plenty of room for distinct spectra.
2. For each target reflectance shape `r_target` under D65, find a non-negative
   coefficient vector c0 that hits the target tristimulus under the relevant
   constraints (linear program).
3. Find the null-space direction `d` that maximally separates the spectra
   (Type A) or maximally separates the L response (Type B).
4. Walk `α` to the boundary that keeps both c0±αd non-negative AND keeps both
   reflectances in [0, 1]. Output spectra are reflectances; SPD = r × D65.
5. Render to sRGB via colour-science's standard chain. Apply Machado-2009
   protanopia simulation for the "what a protanope sees" rendering.

References
----------
  Wyszecki, G., Stiles, W. S. (1982). Color Science. §3.7 (metamerism).
  Brettel, H., Viénot, F., Mollon, J. D. (1997). Computerized simulation of
    color appearance for dichromats. JOSA A, 14(10), 2647–2655.
  Machado, G. M., Oliveira, M. M., Fernandes, L. A. F. (2009). A
    physiologically-based model for simulation of color vision deficiency.
    IEEE Trans. Vis. Comput. Graphics, 15(6), 1291–1298.
"""

from __future__ import annotations

import json
from pathlib import Path

import colour
import numpy as np
from scipy.optimize import linprog

ROOT = Path(__file__).resolve().parent.parent
CONES_PATH = ROOT / "data" / "out" / "cones.json"
OUT_PATH = ROOT / "data" / "out" / "metamers.json"

WL_LO, WL_HI = 380, 780
SHAPE = colour.SpectralShape(WL_LO, WL_HI, 1)

# Basis: 15 Gaussian bumps centered across the visible band. σ=30 nm gives
# heavy overlap → smooth attainable spectra, which is what real reflectances
# look like (no narrow spikes outside lab settings).
BUMP_CENTERS = np.linspace(400, 700, 15)
BUMP_SIGMA = 30.0


def load_cones() -> np.ndarray:
    """Return LMS as a (3, 401) array on the 380..780 axis."""
    if not CONES_PATH.exists():
        raise FileNotFoundError(f"Run cones.py first; missing {CONES_PATH}")
    data = json.loads(CONES_PATH.read_text())
    L = np.array(data["L"])
    M = np.array(data["M"])
    S = np.array(data["S"])
    assert L.shape == (401,)
    return np.stack([L, M, S], axis=0)


def make_basis(wl: np.ndarray) -> np.ndarray:
    """(N_bumps, N_wavelengths) — each row is a Gaussian bump in wavelength."""
    diff = wl[None, :] - BUMP_CENTERS[:, None]
    return np.exp(-0.5 * (diff / BUMP_SIGMA) ** 2)


def d65(wl: np.ndarray) -> np.ndarray:
    """D65 illuminant aligned to our axis. Energy-linear, arbitrary scale."""
    sd = colour.SDS_ILLUMINANTS["D65"].copy().align(SHAPE)
    return sd.values


def spectrum_to_srgb(spectrum: np.ndarray, wl: np.ndarray) -> np.ndarray:
    """Reflectance spectrum → sRGB under D65 (clipped to [0, 1])."""
    sd = colour.SpectralDistribution(dict(zip(wl.tolist(), spectrum.tolist())))
    cmfs = colour.MSDS_CMFS["CIE 1931 2 Degree Standard Observer"].copy().align(SHAPE)
    illum = colour.SDS_ILLUMINANTS["D65"].copy().align(SHAPE)
    XYZ = colour.sd_to_XYZ(sd, cmfs, illum) / 100.0
    rgb = colour.XYZ_to_sRGB(XYZ)
    return np.clip(rgb, 0.0, 1.0)


_PROTANOPE_M = colour.matrix_cvd_Machado2009("Protanomaly", 1.0)


def srgb_protanope(rgb: np.ndarray) -> np.ndarray:
    return np.clip(_PROTANOPE_M @ rgb, 0.0, 1.0)


def rgb_to_hex(rgb: np.ndarray) -> str:
    r, g, b = (int(round(c * 255)) for c in rgb)
    return f"#{r:02x}{g:02x}{b:02x}"


def lp_feasible_c(A: np.ndarray, target: np.ndarray, B: np.ndarray) -> np.ndarray | None:
    """Find c ≥ 0 with A·c == target and B.T·c ∈ [0, 1] (valid reflectance).

    Uses the Chebyshev-center trick: maximize the slack `R` such that c ≥ R and
    B.T·c ≤ 1 - R, which pushes the solution into the interior of the feasible
    polytope. A vertex solution (linprog's default) sits on the boundary, which
    leaves zero room to walk in any direction — fatal for the null-space step.

    `A`: shape (k, N) — k tristimulus constraints (3 for trichromat, 2 for protanope).
    `B`: shape (N, W) — basis matrix; rows are bumps over W wavelengths.
    """
    n_bumps, n_wl = B.shape
    n_var = n_bumps + 1  # variables: [c (N), R (1)]; objective: maximize R.

    obj = np.zeros(n_var)
    obj[-1] = -1.0

    A_eq = np.hstack([A, np.zeros((A.shape[0], 1))])
    b_eq = target

    # -c + R·1 ≤ 0  (forces c ≥ R)
    A_ub_lo = np.hstack([-np.eye(n_bumps), np.ones((n_bumps, 1))])
    b_ub_lo = np.zeros(n_bumps)
    # B.T·c + R·1 ≤ 1  (forces reflectance ≤ 1 - R)
    A_ub_hi = np.hstack([B.T, np.ones((n_wl, 1))])
    b_ub_hi = np.ones(n_wl)

    A_ub = np.vstack([A_ub_lo, A_ub_hi])
    b_ub = np.concatenate([b_ub_lo, b_ub_hi])

    bounds = [(0, None)] * n_bumps + [(0, None)]
    res = linprog(c=obj, A_ub=A_ub, b_ub=b_ub, A_eq=A_eq, b_eq=b_eq,
                  bounds=bounds, method="highs")
    return res.x[:n_bumps] if res.success else None


def find_pair(
    A_constraint: np.ndarray,
    target: np.ndarray,
    B: np.ndarray,
    objective_row: np.ndarray | None,
) -> tuple[np.ndarray, np.ndarray] | None:
    """Find two reflectance spectra hitting `target` under `A_constraint`.

    `objective_row`: optional 1×N row to maximize |A_obj·(c1 - c2)| (for Type B,
    this is the L cone response). If None, picks the null-space direction with
    the largest spectral L2 norm (for Type A).
    """
    c0 = lp_feasible_c(A_constraint, target, B)
    if c0 is None:
        return None

    # Null space of A_constraint via SVD.
    _, _, vt = np.linalg.svd(A_constraint, full_matrices=True)
    null_basis = vt[A_constraint.shape[0]:]  # (N - k, N)

    if objective_row is not None:
        # Pick direction in null space that maximizes |obj · d|.
        proj = null_basis @ objective_row  # (N-k,)
        if np.linalg.norm(proj) < 1e-12:
            d = null_basis[0]
        else:
            d = null_basis.T @ proj
    else:
        # Maximize spectral spread: ||B.T @ d||. Project B.T's row-span onto
        # null space and take the leading direction.
        spectral = null_basis @ B  # (N-k, W); we want d s.t. ||(B.T @ d)|| max
        # Equivalently: principal direction of (null_basis @ B) @ (null_basis @ B).T
        u, s, _ = np.linalg.svd(spectral, full_matrices=False)
        d = null_basis.T @ u[:, 0]

    d = d / np.linalg.norm(d)

    # Walk α to the boundary keeping both c0 ± αd ≥ 0 AND B.T(c0 ± αd) ∈ [0, 1].
    spec0 = B.T @ c0
    spec_d = B.T @ d
    bounds = []
    for c0_i, d_i in zip(c0, d):
        if d_i > 1e-12:
            bounds.append(c0_i / d_i)
        elif d_i < -1e-12:
            bounds.append(-c0_i / d_i)
    for s0_i, sd_i in zip(spec0, spec_d):
        if sd_i > 1e-12:
            bounds.append((1.0 - s0_i) / sd_i)
            bounds.append(s0_i / sd_i)
        elif sd_i < -1e-12:
            bounds.append(-(1.0 - s0_i) / sd_i)
            bounds.append(-s0_i / sd_i)
    if not bounds:
        return None
    alpha = 0.95 * min(b for b in bounds if b > 0)
    if alpha < 1e-6:
        return None
    c1 = c0 + alpha * d
    c2 = c0 - alpha * d
    return B.T @ c1, B.T @ c2


def build_pairs() -> dict:
    wl = np.arange(WL_LO, WL_HI + 1)
    LMS = load_cones()
    B = make_basis(wl)  # (N_bumps, W)
    illum = d65(wl)

    # Reflectance → tristimulus matrix:  LMS · (illum * r) = (LMS * illum) @ r
    # In bump coordinates: c → r = B.T @ c, so tristimulus = (LMS * illum) @ B.T @ c
    A_full = (LMS * illum[None, :]) @ B.T  # (3, N_bumps)
    A_ms = A_full[1:]  # (2, N_bumps), drops L
    L_row = A_full[0:1]  # (1, N_bumps)

    # Target reflectances. Each is a Gaussian-shaped reflectance peaking at the
    # named wavelength, plus a flat baseline. Picked for color variety; the
    # actual perceived colors emerge from the math, not the labels.
    targets = [
        ("warm-red", _bump_target(wl, peak=620, baseline=0.10)),
        ("warm-yellow", _bump_target(wl, peak=580, baseline=0.15)),
        ("neutral-gray", np.full_like(wl, 0.45, dtype=float)),
        ("cool-green", _bump_target(wl, peak=540, baseline=0.10)),
        ("cool-blue", _bump_target(wl, peak=475, baseline=0.10)),
    ]

    pairs = []
    for label, r_target in targets:
        target_lms = (LMS * illum[None, :]) @ r_target
        result = find_pair(A_full, target_lms, B, objective_row=None)
        if result is None:
            print(f"  skip trichromat-match {label}: LP infeasible")
            continue
        s1, s2 = result
        pairs.append(_pair_record(f"tri-{label}", "trichromat_match", label, s1, s2, wl))

    for label, r_target in targets:
        target_ms = ((LMS * illum[None, :]) @ r_target)[1:]  # M, S only
        result = find_pair(A_ms, target_ms, B, objective_row=L_row[0])
        if result is None:
            print(f"  skip protanope-match {label}: LP infeasible")
            continue
        s1, s2 = result
        pairs.append(_pair_record(f"pro-{label}", "protanope_match", label, s1, s2, wl))

    return {
        "wavelengths_nm": wl.tolist(),
        "illuminant": "D65",
        "n_pairs": len(pairs),
        "pairs": pairs,
    }


def _bump_target(wl: np.ndarray, peak: float, baseline: float, sigma: float = 40.0) -> np.ndarray:
    return baseline + (1.0 - baseline) * 0.6 * np.exp(-0.5 * ((wl - peak) / sigma) ** 2)


def _pair_record(
    pair_id: str,
    pair_type: str,
    label: str,
    s1: np.ndarray,
    s2: np.ndarray,
    wl: np.ndarray,
) -> dict:
    rgb1 = spectrum_to_srgb(s1, wl)
    rgb2 = spectrum_to_srgb(s2, wl)
    return {
        "id": pair_id,
        "type": pair_type,
        "label": label,
        "spectra": [
            [round(float(x), 6) for x in s1],
            [round(float(x), 6) for x in s2],
        ],
        "srgb_trichromat": [rgb_to_hex(rgb1), rgb_to_hex(rgb2)],
        "srgb_protanope": [rgb_to_hex(srgb_protanope(rgb1)), rgb_to_hex(srgb_protanope(rgb2))],
    }


def main() -> None:
    data = build_pairs()
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    with OUT_PATH.open("w") as f:
        json.dump(data, f, indent=2)
        f.write("\n")
    size = OUT_PATH.stat().st_size
    print(f"wrote {OUT_PATH.relative_to(ROOT)} ({size} bytes, {data['n_pairs']} pairs)")
    for p in data["pairs"]:
        print(f"  {p['id']:>20s}  {p['type']:>18s}  "
              f"tri={p['srgb_trichromat'][0]} / {p['srgb_trichromat'][1]}  "
              f"pro={p['srgb_protanope'][0]} / {p['srgb_protanope'][1]}")


if __name__ == "__main__":
    main()
