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
2. Find the null-space direction `d` that maximally separates the spectra
   (Type A) or maximally separates the L response (Type B).
3. For each target reflectance shape `r_target` under D65, solve one linear
   program for c0 and the largest `α` such that c0±αd both hit the target,
   stay non-negative, keep reflectance in [0, 1], and keep linear sRGB in
   [0, 1]. Each bound must hold on both sides of c0, so it stays linear in
   (c0, α): M·c0 ± α·|M·d|. Solving for both at once matters, since a c0
   picked first tends to sit on a gamut edge where a symmetric step has no
   room. Output spectra are reflectances; SPD = r × D65.
4. Render to sRGB through the CIE 2015 observer, which shares the Stockman &
   Sharpe cones, so Type A pairs land on one hex. Apply the Machado-2009
   protanopia simulation in linear RGB for the "what a protanope sees" rendering.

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
from scipy.optimize import OptimizeResult, linprog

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


# Rendering uses the CIE 2015 observer: it is the XYZ form of the same Stockman &
# Sharpe cones the pairs are solved with, so a metamer under those cones renders
# as one hex. Its table starts at 390 nm, where our cones are already zero.
RENDER_OBSERVER = "CIE 2015 2 Degree Standard Observer"
RENDER_SHAPE = colour.SpectralShape(390, WL_HI, 1)
RENDER_FROM = 390 - WL_LO

PROTANOPE_M = colour.matrix_cvd_Machado2009("Protanomaly", 1.0)


class NoWalkDirection(Exception):
    pass


def tristimulus(reflectance: np.ndarray) -> np.ndarray:
    """XYZ of a 380..780 nm reflectance under D65, scaled so white has Y = 1."""
    cmfs = colour.MSDS_CMFS[RENDER_OBSERVER].copy().align(RENDER_SHAPE)
    illum = colour.SDS_ILLUMINANTS["D65"].copy().align(RENDER_SHAPE)
    sd = colour.SpectralDistribution(reflectance[RENDER_FROM:], RENDER_SHAPE.wavelengths)
    return colour.sd_to_XYZ(sd, cmfs, illum) / 100.0


def linear_srgb(reflectance: np.ndarray) -> np.ndarray:
    """Unclipped linear sRGB. Linear in the reflectance, so the LP can bound it."""
    white_xy = colour.XYZ_to_xy(tristimulus(np.ones(WL_HI - WL_LO + 1)))
    return colour.XYZ_to_sRGB(
        tristimulus(reflectance), illuminant=white_xy, apply_cctf_encoding=False
    )


def srgb_hex(linear: np.ndarray) -> str:
    encoded = colour.cctf_encoding(np.clip(linear, 0.0, 1.0), function="sRGB")
    r, g, b = (int(round(c * 255)) for c in encoded)
    return f"#{r:02x}{g:02x}{b:02x}"


def protanope_linear(linear: np.ndarray) -> np.ndarray:
    """Machado 2009 protanopia; the matrix is defined on linear RGB."""
    return PROTANOPE_M @ linear


def widest_pair(
    A: np.ndarray, target: np.ndarray, B: np.ndarray, G: np.ndarray, d: np.ndarray
) -> tuple[np.ndarray, float] | None:
    """Find c0 and the largest α such that both c0 ± α·d hit `target` and stay valid.

    `A` (k, N): tristimulus rows. `B` (N, W): the bump basis. `d` (N,): a unit
    null-space step. `G` (3, N): linear sRGB per bump, or (0, N) when `A` already
    fixes the color, since rows nearly parallel to `A`'s leave HiGHS unable to solve.
    """
    n_bumps = len(d)

    def floor_rows(M: np.ndarray) -> np.ndarray:  # M·c0 - α|M·d| ≥ 0
        return np.hstack([-M, np.abs(M @ d)[:, None]])

    def ceiling_rows(M: np.ndarray) -> np.ndarray:  # M·c0 + α|M·d| ≤ 1
        return np.hstack([M, np.abs(M @ d)[:, None]])

    eye = np.eye(n_bumps)
    A_ub = np.vstack([
        floor_rows(eye),
        floor_rows(B.T),
        ceiling_rows(B.T),
        floor_rows(G),
        ceiling_rows(G),
    ])
    b_ub = np.concatenate([
        np.zeros(n_bumps),
        np.zeros(B.shape[1]),
        np.ones(B.shape[1]),
        np.zeros(len(G)),
        np.ones(len(G)),
    ])
    # Cone rows run to ~1e3 against bounds of 1; unit rows keep HiGHS well scaled.
    row_norms = np.linalg.norm(A, axis=1)
    A_eq = np.hstack([A / row_norms[:, None], np.zeros((A.shape[0], 1))])
    b_eq = target / row_norms

    def solve(objective: np.ndarray, alpha_floor: float) -> OptimizeResult:
        bounds = [(0, None)] * n_bumps + [(alpha_floor, None)]
        return linprog(c=objective, A_ub=A_ub, b_ub=b_ub, A_eq=A_eq, b_eq=b_eq,
                       bounds=bounds, method="highs")

    widest = solve(np.append(np.zeros(n_bumps), -1.0), 0.0)
    if widest.status == 2:
        return None
    if widest.status == 3:
        raise NoWalkDirection(f"step moves no bound, so α is unbounded: {d}")
    if not widest.success:
        raise RuntimeError(f"linprog failed: {widest.message}")

    # The widest α is unique but the c0 reaching it often is not, and which one
    # HiGHS returns then varies with floating-point details across platforms.
    # Among the widest pairs, take the one with the least total coefficient.
    alpha = float(widest.x[-1])
    canonical = solve(np.append(np.ones(n_bumps), 0.0), alpha * (1 - 1e-6))
    if not canonical.success:
        raise RuntimeError(f"linprog failed picking c0: {canonical.message}")
    return canonical.x[:n_bumps], float(canonical.x[-1])


def find_pair(
    A_constraint: np.ndarray,
    target: np.ndarray,
    B: np.ndarray,
    G: np.ndarray,
    objective_row: np.ndarray | None,
) -> tuple[np.ndarray, np.ndarray] | None:
    """Find two reflectance spectra hitting `target` under `A_constraint`.

    `objective_row`: optional 1×N row to maximize |A_obj·(c1 - c2)| (for Type B,
    this is the L cone response). If None, picks the null-space direction with
    the largest spectral L2 norm (for Type A).
    """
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

    solution = widest_pair(A_constraint, target, B, G, d)
    if solution is None:
        return None
    c0, alpha = solution
    if alpha < 1e-6:
        return None
    c1 = c0 + alpha * d
    c2 = c0 - alpha * d
    return B.T @ c1, B.T @ c2


def build_pairs() -> dict:
    wl = np.arange(WL_LO, WL_HI + 1)
    LMS = load_cones()
    B = make_basis(wl)  # (N_bumps, W)
    G = np.stack([linear_srgb(bump) for bump in B], axis=1)  # (3, N_bumps)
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
        target_rgb = linear_srgb(r_target)
        if not ((target_rgb >= 0.0).all() and (target_rgb <= 1.0).all()):
            print(f"  skip trichromat-match {label}: target is outside sRGB")
            continue
        target_lms = (LMS * illum[None, :]) @ r_target
        # Both spectra share the target's color, so the gamut check above covers them.
        no_gamut_rows = np.empty((0, B.shape[0]))
        result = find_pair(A_full, target_lms, B, no_gamut_rows, objective_row=None)
        if result is None:
            print(f"  skip trichromat-match {label}: no valid pair")
            continue
        s1, s2 = result
        pairs.append(_pair_record(f"tri-{label}", "trichromat_match", label, s1, s2, wl))

    for label, r_target in targets:
        target_ms = ((LMS * illum[None, :]) @ r_target)[1:]  # M, S only
        result = find_pair(A_ms, target_ms, B, G, objective_row=L_row[0])
        if result is None:
            print(f"  skip protanope-match {label}: no valid pair")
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
    rgb1 = linear_srgb(s1)
    rgb2 = linear_srgb(s2)
    return {
        "id": pair_id,
        "type": pair_type,
        "label": label,
        "spectra": [
            [round(float(x), 6) for x in s1],
            [round(float(x), 6) for x in s2],
        ],
        "srgb_trichromat": [srgb_hex(rgb1), srgb_hex(rgb2)],
        "srgb_protanope": [srgb_hex(protanope_linear(rgb1)), srgb_hex(protanope_linear(rgb2))],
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
