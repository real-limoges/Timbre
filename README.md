# Timbre

Color data-prep for the Fugue color chapter. See `CLAUDE.md` for full context.

In music, *timbre* is the spectral content (overtone profile) that distinguishes one
instrument from another — literally "color of sound." A spectral-data-prep repo named
after the musical term for color, sitting next to Fugue.

## What it produces

Four small JSON artifacts in `data/out/`, consumed at compile time by Fugue:

- `gamut.json` — CIE 1931 spectral locus + sRGB / DCI-P3 / Rec. 2020 triangles.
- `cones.json` — Stockman & Sharpe 2-deg cone fundamentals (L, M, S), 1 nm steps.
- `metamers.json` — curated metamer pairs (trichromat ≡, protanope ≠) and vice versa.
- `wcs/<lang>.json` — per-language Berkeley WCS aggregations (modal term, consensus).

## Usage

```sh
just setup             # install deps, turn on the pre-push hook
just all               # regenerate every artifact
just gamut             # one product
just pre-push          # lint, tests, and data/out matches what's committed (CI runs this too)
just sync-fugue        # cp data/out/* into ../fugue/priv/color/
```

Every download is pinned by sha256 in its script; a mismatch stops the run.

Each script is independent and runs offline. `data/raw/` caches downloads (gitignored);
`data/out/` is committed.

## Sources & citations

- **Berkeley WCS:** Kay, Cook, Berlin, Maffi. <https://www1.icsi.berkeley.edu/wcs/data.html>. Public domain.
- **Stockman & Sharpe (2000):** 2-deg cone fundamentals. <https://www.cvrl.org/>.
- **CIE 1931 colorimetric system:** standard 2-deg observer, via `colour-science`.
- **CIE 2015 colorimetric system:** 2-deg observer built on the Stockman & Sharpe cones, via `colour-science`.
  It renders the metamer pairs.

## Layout

```
src/        # one .py per artifact
data/raw/   # cached downloads (gitignored)
data/out/   # generated JSON (committed)
tests/      # smoke tests
justfile    # `just all`, `just <product>`, `just pre-push`, `just sync-fugue`
```
