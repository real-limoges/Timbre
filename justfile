out := "data/out"
fugue := env("FUGUE", "../fugue")

all: gamut cones wcs metamers

gamut:
    uv run python src/gamut.py

cones:
    uv run python src/cones.py

wcs:
    uv run python src/wcs.py

metamers:
    uv run python src/metamers.py

lint:
    uv run ruff check

# The tests regenerate every artifact in data/out.
test:
    uv run pytest

# Regenerated artifacts must match the committed ones.
fresh-outputs:
    git diff --exit-code --stat -- {{out}}
    test -z "$(git ls-files --others --exclude-standard -- {{out}})"

# Run by the pre-push hook and by CI.
pre-push: lint test fresh-outputs

setup:
    git config core.hooksPath .githooks
    uv sync

clean:
    rm -f {{out}}/*.json
    rm -rf data/raw

# Manual sync into Fugue. Set FUGUE if the repo lives elsewhere.
sync-fugue:
    #!/usr/bin/env bash
    mkdir -p {{fugue}}/priv/color/wcs
    for f in gamut.json cones.json metamers.json; do
      [ -f {{out}}/$f ] && cp {{out}}/$f {{fugue}}/priv/color/$f && echo "  $f" || true
    done
    cp {{out}}/wcs/*.json {{fugue}}/priv/color/wcs/ 2>/dev/null || true
