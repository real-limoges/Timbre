"""Berkeley World Color Survey aggregation for the §5 spine.

Per language, aggregates per-chip term assignments across speakers into:

  - `modal_term`: most common term assigned to a chip
  - `consensus`: fraction of speakers who agreed with the modal term
  - `n_speakers`: how many of the language's speakers labeled the chip
  - `terms`: the language's term inventory
  - `term_colors`: a representative sRGB hex for each term

Outputs one JSON per language to `data/out/wcs/<slug>.json`.

Data source
-----------
Canonical WCS data is hosted by Berkeley:

    https://www1.icsi.berkeley.edu/wcs/data/20041016/WCS-Data-20110316.zip
    https://www1.icsi.berkeley.edu/wcs/data/cnum-maps/cnum-vhcm-lab-new.txt

That host is intermittently unreachable. As a fallback we pull the same files
from the `jvosten/wcs` GitHub mirror (an R package that vendors the WCS .txt
files unmodified). Both routes give bit-identical contents; cite Berkeley.

References
----------
  Cook, R. S., Kay, P., Regier, T. (2005). The World Color Survey database.
    Handbook of Categorization in Cognitive Science, 223-242.
  Berlin, B., Kay, P. (1969). Basic Color Terms. UC Press.

Aggregation choices (an argument the chapter makes)
---------------------------------------------------
- `modal_term`: plurality vote across speakers per chip. Ties broken by the term
  that has higher overall frequency in the language (stable, non-arbitrary).
- `consensus`: count(modal_term) / n_speakers_who_responded — agreement rate
  conditional on producing a label, NOT total speakers. Speakers who skipped a
  chip don't get counted as "disagreement". Alternative would be
  count / total_speakers, which biases consensus down in languages where chip
  refusals were common; we'd prefer to call those chips low `n_speakers` rather
  than low `consensus`.
- `term_colors`: vote-weighted CIELAB centroid of chips that received the term,
  converted to sRGB through colour-science's standard Lab→XYZ→sRGB chain. We
  average in Lab rather than Munsell because Munsell hue is circular-categorical
  (averaging "5R" and "10YR" requires either circular statistics or a
  conversion to a Euclidean space anyway, so we just do the Euclidean average
  in the space we'll convert through). Out-of-gamut sRGB results are clipped
  to [0, 1] componentwise — fine for splash visuals, not for round-tripping.
"""

from __future__ import annotations

import csv
import hashlib
import json
import re
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

import colour
import numpy as np
import requests

ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = ROOT / "data" / "raw" / "wcs"
OUT_DIR = ROOT / "data" / "out" / "wcs"

# GitHub mirror — bit-identical to Berkeley canonical, used because the Berkeley
# host is intermittently unreachable. Citations still point at Berkeley.
# Pinned to a commit so an upstream push can't change our inputs.
MIRROR_BASE = (
    "https://raw.githubusercontent.com/jvosten/wcs/"
    "f4769b9f2faa2ebd907fc91a65982f49f28146e2/data-raw"
)
RAW_SHA256 = {
    "term.txt": "5498b156aed2f82599e81e54af49d546d3e98695fb16ac9b31efb1d810cca971",
    "chip.txt": "f8541965f3a4a1cc86ee6402d82f696276e235256b08bacce3294e1784418379",
    "dict.txt": "1b2d034166e2ea38faa00eab85f773ac3119b2231d9db56fdacc4da156f03203",
    "cnum-vhcm-lab-new.txt": "82864ac378e051b6daa85e396f8e6f6d187c56d815938914b580e046dd95e3dc",
    "spkr-lsas.txt": "6c48ebb6c15e9c1e9940df634daef2f5144e4d96b6727615b60239f267a0753d",
    "wcs_iso_codes.csv": "90da94aaf5d396b1e5524e1a5a155faec2cdc89207f9b8301592f72696e9181f",
}

# Pick languages by lang_nr (LNUM in WCS files). Adjust by hand after eyeballing
# the data — the choice is itself a §5 decision. WCS does NOT include English
# or Berinmo; English baseline must be sourced elsewhere if the chapter wants
# it, and Berinmo is from Davidoff/Davies/Roberson (1999), not WCS.
DEFAULT_LANGS = (
    92,   # Tarahumara (Central) — Uto-Aztecan, Mexico
    51,   # Kalam — East New Guinea Highlands (a "grue" language candidate)
    77,   # Nafaanra — Niger-Congo, Ghana (small basic-term inventory)
    103,  # Walpiri — Pama-Nyungan, Australia
)


class ChecksumMismatch(Exception):
    pass


def verified(name: str, content: bytes, source: str) -> bytes:
    digest = hashlib.sha256(content).hexdigest()
    if digest != RAW_SHA256[name]:
        raise ChecksumMismatch(f"{source}: sha256 {digest}, expected {RAW_SHA256[name]}")
    return content


def fetch(name: str) -> Path:
    path = RAW_DIR / name
    if path.exists():
        verified(name, path.read_bytes(), str(path))
        return path
    url = f"{MIRROR_BASE}/{name}"
    resp = requests.get(url, timeout=120)
    resp.raise_for_status()
    content = verified(name, resp.content, url)
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    return path


def load_languages() -> dict[int, dict[str, str]]:
    path = fetch("wcs_iso_codes.csv")
    out: dict[int, dict[str, str]] = {}
    with path.open() as f:
        reader = csv.DictReader(f)
        for row in reader:
            try:
                nr = int(row["lang_nr"])
            except (ValueError, KeyError):
                continue
            out[nr] = {
                "name": row["lang_name"].strip(),
                "iso": row.get("iso_693_3", "").strip(),
                "family": row.get("family", "").strip(),
                "country": row.get("lang_country", "").strip(),
            }
    return out


def load_chip_lab() -> dict[int, tuple[str, tuple[float, float, float]]]:
    """cnum → (chip_id like "E29", (L*, a*, b*))."""
    chip_path = fetch("chip.txt")
    cnum_to_id: dict[int, str] = {}
    with chip_path.open() as f:
        for line in f:
            parts = line.rstrip("\n").split("\t")
            if len(parts) < 4:
                continue
            cnum_to_id[int(parts[0])] = parts[3]

    lab_path = fetch("cnum-vhcm-lab-new.txt")
    out: dict[int, tuple[str, tuple[float, float, float]]] = {}
    with lab_path.open() as f:
        for line in f:
            if line.startswith("#") or not line.strip():
                continue
            parts = line.rstrip("\n").split("\t")
            if len(parts) < 9:
                continue
            cnum = int(parts[0])
            L = float(parts[6])
            a = float(parts[7])
            b = float(parts[8])
            chip_id = cnum_to_id.get(cnum)
            if chip_id is None:
                continue
            out[cnum] = (chip_id, (L, a, b))
    return out


def load_terms_dict() -> dict[tuple[int, str], str]:
    """(LNUM, WCSC) → transcription. Each language's term abbreviations decode
    to a native-language transcription via dict.txt."""
    path = fetch("dict.txt")
    out: dict[tuple[int, str], str] = {}
    with path.open() as f:
        for line in f:
            if line.startswith("#"):
                continue
            parts = line.rstrip("\n").split("\t")
            if len(parts) < 4:
                continue
            try:
                lnum = int(parts[0])
            except ValueError:
                continue
            tran, wcsc = parts[2].strip(), parts[3].strip()
            out[(lnum, wcsc)] = tran
    return out


def load_terms_for_language(lnum: int) -> dict[int, dict[str, int]]:
    """cnum → {term_code: vote_count}. Only entries where speakers gave a real
    term (not "*", which marks no-response)."""
    path = fetch("term.txt")
    chip_votes: dict[int, Counter[str]] = defaultdict(Counter)
    with path.open() as f:
        for line in f:
            parts = line.rstrip("\n").split("\t")
            if len(parts) < 4:
                continue
            try:
                if int(parts[0]) != lnum:
                    continue
                cnum = int(parts[2])
            except ValueError:
                continue
            term = parts[3].strip()
            if not term or term == "*":
                continue
            chip_votes[cnum][term] += 1
    return {c: dict(v) for c, v in chip_votes.items()}


def lab_to_hex(L: float, a: float, b: float) -> str:
    lab = np.array([L, a, b])
    xyz = colour.Lab_to_XYZ(lab)
    rgb = colour.XYZ_to_sRGB(xyz)
    rgb = np.clip(rgb, 0.0, 1.0)
    r, g, bl = (int(round(c * 255)) for c in rgb)
    return f"#{r:02x}{g:02x}{bl:02x}"


def aggregate(lnum: int, lang_meta: dict, chip_lab: dict, terms_dict: dict) -> dict:
    chip_votes = load_terms_for_language(lnum)
    if not chip_votes:
        raise ValueError(f"no term data for lnum={lnum}")

    overall = Counter()
    for votes in chip_votes.values():
        overall.update(votes)

    chips_out: dict[str, dict] = {}
    for cnum, votes in chip_votes.items():
        chip_meta = chip_lab.get(cnum)
        if chip_meta is None:
            continue
        chip_id = chip_meta[0]
        n = sum(votes.values())
        # Plurality with overall-frequency tiebreak — stable and reproducible.
        modal = max(votes.items(), key=lambda kv: (kv[1], overall[kv[0]]))[0]
        chips_out[chip_id] = {
            "modal_term": modal,
            "consensus": round(votes[modal] / n, 4),
            "n_speakers": n,
        }

    # Term colors: vote-weighted CIELAB centroid → sRGB.
    term_lab_sum: dict[str, np.ndarray] = {}
    term_weight: dict[str, int] = defaultdict(int)
    for cnum, votes in chip_votes.items():
        meta = chip_lab.get(cnum)
        if meta is None:
            continue
        lab = np.array(meta[1])
        for term, count in votes.items():
            term_lab_sum[term] = term_lab_sum.get(term, np.zeros(3)) + lab * count
            term_weight[term] += count

    term_colors: dict[str, str] = {}
    term_transcriptions: dict[str, str] = {}
    for term, total in term_lab_sum.items():
        avg = total / term_weight[term]
        term_colors[term] = lab_to_hex(*avg)
        tran = terms_dict.get((lnum, term))
        if tran:
            term_transcriptions[term] = tran

    terms_sorted = sorted(overall, key=lambda t: -overall[t])

    return {
        "language": lang_meta["name"],
        "lang_nr": lnum,
        "iso_639_3": lang_meta["iso"],
        "family": lang_meta["family"],
        "country": lang_meta["country"],
        "n_speakers": _count_speakers(lnum),
        "chips": chips_out,
        "terms": terms_sorted,
        "term_colors": term_colors,
        "term_transcriptions": term_transcriptions,
    }


def _count_speakers(lnum: int) -> int:
    path = fetch("spkr-lsas.txt")
    speakers: set[str] = set()
    with path.open() as f:
        for line in f:
            parts = line.rstrip("\n").split("\t")
            if len(parts) >= 2 and parts[0].strip() == str(lnum):
                speakers.add(parts[1].strip())
    return len(speakers)


_SLUG_RE = re.compile(r"[^a-z0-9]+")


def slugify(name: str) -> str:
    norm = unicodedata.normalize("NFKD", name)
    ascii_ = norm.encode("ascii", "ignore").decode()
    return _SLUG_RE.sub("-", ascii_.lower()).strip("-")


def main(lnums: tuple[int, ...] = DEFAULT_LANGS) -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for f in RAW_SHA256:
        fetch(f)
    languages = load_languages()
    chip_lab = load_chip_lab()
    terms_dict = load_terms_dict()

    for lnum in lnums:
        if lnum not in languages:
            print(f"  skip {lnum}: no language metadata")
            continue
        meta = languages[lnum]
        data = aggregate(lnum, meta, chip_lab, terms_dict)
        out_path = OUT_DIR / f"{slugify(meta['name'])}.json"
        with out_path.open("w") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
            f.write("\n")
        print(
            f"wrote {out_path.relative_to(ROOT)} "
            f"({out_path.stat().st_size} bytes, "
            f"{len(data['chips'])} chips, {len(data['terms'])} terms)"
        )


if __name__ == "__main__":
    main()
