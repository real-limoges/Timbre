# Timbre

Color data-prep for the Fugue color chapter. Companion to `lib/fugue_web/live/color/CLAUDE.md` (Fugue) and `petri/prism-plan.md`.

## What this is

A small Python repo of one-shot data-prep scripts. Each script ingests a public-domain source (Berkeley WCS, Stockman & Sharpe cone fundamentals, CIE chromaticity tables) and emits a small static JSON file consumed at compile time by Fugue. Runs offline, infrequently — only when source data or aggregation choices change. Outputs commit both here (`data/out/`) and into Fugue's `priv/color/`.

The name: in music, *timbre* is "tone color" — the spectral content (overtone profile) that distinguishes one instrument from another. The word literally means *color of sound*. So a spectral-data-prep repo named after the musical term for color, sitting next to Fugue, Funktor, and Hazy. Triple-axis pun (music, spectra, color); fits the existing ecosystem on every one.

Not in Fugue because:
- It's Python, not Elixir.
- It runs offline; runtime Fugue never sees it.
- The aggregation choices (especially WCS modal-term computation) are themselves arguments the chapter makes — they belong next to the code that makes them, with comments and references, not buried in `priv/`.

Not in petri because petri is the freestanding-C-to-WASM dish. Mixing Python data-prep into it would break the metaphor and the toolchain.

## What it produces

Four data products. Each script is independent; running one doesn't depend on the others.

### 1. WCS aggregation (`wcs.py`)

The §5 spine. Downloads the World Color Survey from `https://www1.icsi.berkeley.edu/wcs/data.html`, picks a small set of languages, aggregates speaker responses into per-chip statistics.

Source shape: `speaker_id, chip_id, term` (~25 speakers × 330 chips per language, plain text).

Per language, output:
```json
{
  "language": "Kalam",
  "chips": {
    "E29": { "modal_term": "M", "consensus": 0.6, "n_speakers": 25 },
    ...
  },
  "terms": ["M", "B", "K", ...],
  "term_colors": { "M": "#437187", ... },
  "term_transcriptions": { "M": "muk", ... }
}
```

`modal_term`, the `term_colors` keys, and `terms` are all WCS **term codes** (short uppercase abbreviations), not readable words — join through `term_transcriptions` for human labels (the README documents this contract). `modal_term` is the most common term assigned to that chip across speakers. `consensus` is the fraction of speakers who agreed with the modal term. `term_colors` is the chip-grid color the renderer uses for each term — picked by averaging the CIELAB coordinates of the chips that received that term and converting to sRGB.

Languages shipped: **Tarahumara-Central (92), Kalam (51), Nafaanra (77), Walpiri (103)** — picked by hand after eyeballing the data (see the `DEFAULT_LANGS` comment in `src/wcs.py`). The original plan named an English baseline and Berinmo, but **WCS contains neither**; that feasibility was investigated and closed (see Open questions #1). Nafaanra (3-way grue) and Kalam carry the "category boundaries differ from English" argument from fully public, pipeline-native data.

**The aggregation method matters and is an argument the chapter makes.** Document it in code comments with a citation. If alternative methods produce visibly different category boundaries, generate them too and let the chapter compare — but only if the chapter actually engages with the comparison. Otherwise pick one and explain why.

### 2. Cone fundamentals (`cones.py`)

The §2 / §6 protanope toggle. Stockman & Sharpe 2000, 2-deg cone fundamentals, energy-linear, normalized to peak 1.0. 401 entries (380–780 nm at 1 nm steps) × 3 cones (L, M, S).

Output: `cones.json` with three flat arrays.

Source: CVRL's `linss2_10e_1.csv` (`https://www.cvrl.org/`), read from the copy `colour-science` bundles, so the build needs no network.
Cite CVRL.

Used by:
- §2 SVG curves (Fugue reads the JSON at compile time, renders three smooth paths).
- §3 metamerism generation (`metamers.py` consumes this).
- `petri/cones/` if it ever ships (the C module embeds the same tables).

### 3. Metamer pair generation (`metamers.py`)

The §3 splash. Pairs of spectra that:
- Integrate to identical (L, M, S) activations under the full trichromat fundamentals.
- Integrate to *visibly different* activations when L is removed (protanope).

Or vice versa: pairs that match for protanope but split for trichromat. The chapter wants both directions.

Approach: start from a target trichromat tristimulus, sample a basis of smooth spectra (Gaussian bumps or low-order polynomials over wavelength), solve for two distinct convex combinations that both hit the target. Then check the protanope (M, S) projection — keep pairs where the protanope distance between the two spectra exceeds a threshold.

Output: `metamers.json` — array of pairs, each pair containing two 401-entry spectra plus pre-computed sRGB rendering for the trichromat and protanope cases. ~10 hand-picked pairs is enough; the splash isn't a generator, it's a curated demo.

`colour-science` handles the spectrum → XYZ → sRGB chain cleanly. Don't roll it from scratch.

### 4. Gamut + chromaticity geometry (`gamut.py`)

The §4 horseshoe. Pre-computes:
- The CIE 1931 chromaticity spectral locus (the horseshoe outline, ~70 vertices).
- sRGB / DCI-P3 / Rec. 2020 triangle vertices in chromaticity coordinates.
- The Planckian locus (optional, only if the chapter wants it).

Output: `gamut.json` — three vertex arrays. Tiny, < 5 KB.

The most trivial product; you could hand-bake the values and skip the script. Keep it as a script anyway so the source-of-truth is checked in alongside the others, and so future tweaks (different observer, 1964 instead of 1931) don't require hunting.

## Toolchain

- **Python 3.14** (`.python-version`), managed by **`uv`**.
- **`colour-science`** for all spectral → tristimulus → sRGB work. This package is the reason Timbre is Python and not Ruby; it's the canonical, maintained library for colorimetric math, and rolling spectral transforms by hand is exactly how subtle bugs land in published figures.
- **`numpy`** for array work (transitively pulled by `colour-science` anyway).
- **`requests`** for the WCS download. Cache locally.
- No notebooks. Plain `.py` files, runnable as `uv run python src/wcs.py`. Notebooks are great for exploration, but the committed scripts are what produce the artifacts — keep them executable and diff-able.

## Output format

JSON. Reasoning:
- Human-diffable (matters when an aggregation choice changes and a chip flips category).
- Trivial for Fugue to parse at compile time with `Jason.decode!/1` inside a module attribute.
- Total size across all four products is well under 200 KB. Compile-time parse cost is irrelevant.

`.exs`/Erlang term format would be marginally faster at compile but loses diff-ability. Not worth it.

Where the JSON lives in Fugue: `priv/color/wcs/<language>.json`, `priv/color/cones.json`, `priv/color/metamers.json`, `priv/color/gamut.json`. Read at compile time so they bake into the release.

## File structure

```
timbre/
├── pyproject.toml         # uv-managed
├── uv.lock
├── README.md
├── CLAUDE.md              # this file
├── src/
│   ├── wcs.py
│   ├── cones.py
│   ├── metamers.py
│   └── gamut.py
├── data/
│   ├── raw/               # cached downloads, .gitignored
│   └── out/               # generated artifacts, committed
├── tests/                 # tiny smoke tests per script
└── justfile               # `just all`, `just wcs`, `just pre-push`, etc.
```

`data/raw/` gitignored to keep the repo small; the scripts re-download on a fresh clone. Cache so iteration is fast.

`data/out/` committed. Fugue pulls from these via manual `cp` (or a one-time mix task) — the data changes infrequently enough that automation is overkill.

## Sync into Fugue

Two reasonable shapes:

**A. Manual copy.** Run `just all` here, `cp data/out/* ../fugue/priv/color/`, commit on the Fugue side. Honest about how rarely it runs.

**B. Submodule.** Add `timbre/` as a submodule under Fugue's `priv/color/_src/` and have a mix task copy the artifacts. More plumbing, less manual error.

Lean (A) until it bites. The data really does change infrequently — once when a language is picked, once if an aggregation argument shifts.

## Build order

1. `gamut.py` first. Trivial. Gets the JSON shape and the Fugue-side compile-in pipeline working end-to-end on a 5 KB artifact before anything bigger.
2. `cones.py` second. Single source download, a couple of array transforms, output. Validates the `colour-science` install and the spectral-data-handling pattern.
3. `wcs.py` third. The biggest one — picks-of-languages, aggregation, term-color decisions. Will iterate.
4. `metamers.py` last. Depends on `cones.py` output. Most numerically delicate (the optimization to find matched-but-distinct spectra needs care).

Don't try to ship all four at once. Each one validates the next.

## Open questions

1. **Languages for §5.** *Resolved.* Roster is Tarahumara-Central, Kalam, Nafaanra, Walpiri (all in WCS, all public). English and Berinmo are **not in WCS** and were investigated separately: **Berinmo is not possible** from public data (raw per-speaker responses are author-held, and it used a 160-chip array that doesn't map to the WCS 330) — dropped. **English** has an ideal-shape source (Lindsey & Brown 2014, exact WCS 330 array, per-speaker) but no located public download — a stretch goal contingent on acquiring that data, nothing to build today.
2. **Sync mechanism (A vs B).** Defer until the manual copy actually feels annoying.
3. **Term colors in WCS output.** Munsell-average-to-sRGB is the obvious method, but flat ones (one color per term, picked by hand) might read better in the splash. Decide when §5 starts rendering.
4. **Metamer pair count.** 10 is the starting point. If the splash design wants the user to flip through them, more is better; if it's a static side-by-side, 2-3 is enough.
5. **Whether `cones.py` outputs in 1 nm or 5 nm steps.** 1 nm is the published resolution and 401 floats × 3 cones is still tiny. Default to 1 nm; resample later if any consumer wants coarser.
6. **License of derived data.** WCS is public domain. Stockman & Sharpe is published with a permissive use clause. Cite both in the README, mirror the citations into Fugue's chapter footer.

## Things to remember when coming back to this

- **The aggregation choices ARE arguments the chapter makes.** Don't hide them in lambdas; comment them with citations and the reason for the choice. Future-you will want to know why `consensus_score` is computed one way and not another.
- **Don't optimize. The scripts run offline, manually, rarely.** Clarity beats speed by a mile.
- **The repo is deliberately small.** Four scripts, four artifacts. If a fifth wants to be added, ask whether it really belongs here or whether it's actually a Fugue concern.
- **`colour-science` is the right dependency.** Don't roll spectral transforms by hand "to keep dependencies thin." That's how subtle bugs land in published figures.