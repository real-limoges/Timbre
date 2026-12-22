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

## Artifact schemas

### `gamut.json`
```json
{
  "observer": "CIE 1931 2 Degree Standard Observer",
  "spectral_locus": [ { "wavelength": 380, "x": 0.1741, "y": 0.0050 }, ... ],  // ~81 horseshoe vertices
  "gamuts": [
    {
      "name": "sRGB",                                    // also "DCI-P3", "ITU-R BT.2020"
      "primaries": { "R": [x,y], "G": [x,y], "B": [x,y] },
      "white": [x, y]
    }, ...
  ]
}
```

### `cones.json`
```json
{
  "observer": "Stockman & Sharpe 2-deg cone fundamentals (2000)",
  "units": "energy-linear, peak-normalized to 1.0",
  "source": "http://www.cvrl.org/...",
  "step_nm": 1,
  "wavelengths_nm": [380, 381, ..., 780],   // 401 entries
  "L": [...], "M": [...], "S": [...]        // 401 each, parallel to wavelengths_nm
}
```

### `metamers.json`
```json
{
  "wavelengths_nm": [380, ..., 780],        // 401 entries, shared by all spectra
  "illuminant": "D65",
  "n_pairs": 10,
  "pairs": [
    {
      "id": "...", "type": "...", "label": "...",
      "spectra": [[...401...], [...401...]], // the two metameric reflectances
      "srgb_trichromat": ["#rrggbb", "#rrggbb"],  // how each looks to a trichromat (≈ identical)
      "srgb_protanope":  ["#rrggbb", "#rrggbb"]   // how each looks to a protanope (visibly split)
    }
  ]
}
```

### `wcs/<lang>.json`
```json
{
  "language": "Kalam",
  "lang_nr": 51,                 // WCS LNUM
  "iso_639_3": "...",
  "family": "...", "country": "...",
  "n_speakers": 25,
  "chips": {
    "E29": { "modal_term": "M", "consensus": 0.6, "n_speakers": 25 }, ...
  },
  "terms": ["M", "B", "K", ...],          // full term-code inventory, sorted by frequency
  "term_colors": { "M": "#437187", ... }, // representative sRGB per term code
  "term_transcriptions": { "M": "muk", ... }  // term code → native transcription
}
```

**Term codes vs. transcriptions — the rendering contract.** Throughout the WCS files,
`modal_term`, the keys of `term_colors`, and the entries of `terms` are all WCS
**term codes** (WCSC) — short uppercase abbreviations like `M`, `B`, `ST`. These are
*not* meant to be shown to a reader. To get a human-readable label, join through
`term_transcriptions`, which maps every code to its native-language transcription
(e.g. `"M" → "muk"`, `"ST" → "siyó"`). The transcription map is complete: every code
that appears in `terms`/`term_colors`/`modal_term` has an entry.

Note that `terms` is the *full* inventory of every code that received any vote (often
60+ codes), while only a handful are ever modal for a chip. If the §5 renderer wants
just the salient categories, derive them from the distinct `modal_term` values across
`chips`, not from the length of `terms`.

## Languages (§5)

Selected by hand after eyeballing the data — the choice is itself an argument the
chapter makes (see the `DEFAULT_LANGS` comment in `src/wcs.py`). WCS contains neither
English nor Berinmo; their feasibility was investigated and closed: **Berinmo is not
possible** from public data (author-held raw responses + an incompatible 160-chip array)
and is dropped; **English** has an ideal source (Lindsey & Brown 2014, exact WCS 330
array, per-speaker) but no located public download, so it's a stretch goal contingent on
acquiring that data — not part of this release.

| LNUM | Language            | Family       | Country   | Why |
|------|---------------------|--------------|-----------|-----|
| 92   | Tarahumara (Central) | Uto-Aztecan  | Mexico    | mid-size inventory |
| 51   | Kalam               | Trans–New Guinea | Papua New Guinea | a "grue" candidate |
| 77   | Nafaanra            | Niger-Congo  | Ghana     | small basic-term inventory (3-way grue) |
| 103  | Walpiri             | Pama-Nyungan | Australia | large inventory, desert palette |

## Aggregation method (an argument the chapter makes)

Documented in full in the `src/wcs.py` module docstring. In brief:

- **`modal_term`** — plurality vote across speakers per chip; ties broken by overall
  term frequency in the language (stable, reproducible).
- **`consensus`** — `count(modal_term) / speakers_who_responded`, i.e. agreement
  *conditional on producing a label*. Skipped chips lower `n_speakers`, not `consensus`.
- **`term_colors`** — vote-weighted CIELAB centroid of the chips a term was applied to,
  converted to sRGB and clipped to gamut. (Averaged in Lab, not Munsell, because
  Munsell hue is circular-categorical.)

## Sources & citations

- **Berkeley WCS:** Kay, Cook, Berlin, Maffi. <https://www1.icsi.berkeley.edu/wcs/data.html>. Public domain.
- **Stockman & Sharpe (2000):** 2-deg cone fundamentals. <https://www.cvrl.org/>.
- **CIE 1931 colorimetric system:** standard 2-deg observer, via `colour-science`.
- **CIE 2015 colorimetric system:** 2-deg observer built on the Stockman & Sharpe cones, via `colour-science`.
  It renders the metamer pairs.

## Sync into Fugue

`make sync-fugue` copies `data/out/*` into `../fugue/priv/color/`. The Fugue path
defaults to `../fugue`; override it if your checkout lives elsewhere:

```sh
make sync-fugue FUGUE=/path/to/fugue
```

It runs rarely and by hand — the data changes only when a language is picked or an
aggregation choice shifts.

## Layout

```
src/        # one .py per artifact
data/raw/   # cached downloads (gitignored)
data/out/   # generated JSON (committed)
tests/      # smoke tests
justfile    # `just all`, `just <product>`, `just pre-push`, `just sync-fugue`
```
