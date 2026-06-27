.PHONY: all gamut cones wcs metamers test clean sync-fugue

PY := uv run python
OUT := data/out

all: gamut cones wcs metamers

gamut:
	$(PY) src/gamut.py

cones:
	$(PY) src/cones.py

wcs:
	$(PY) src/wcs.py

metamers:
	$(PY) src/metamers.py

test:
	uv run pytest

clean:
	rm -f $(OUT)/*.json
	rm -rf data/raw

# Manual sync into Fugue. Adjust FUGUE path if the repo lives elsewhere.
FUGUE ?= ../fugue
sync-fugue:
	mkdir -p $(FUGUE)/priv/color/wcs
	@for f in gamut.json cones.json metamers.json; do \
	  [ -f $(OUT)/$$f ] && cp $(OUT)/$$f $(FUGUE)/priv/color/$$f && echo "  $$f" || true; \
	done
	@cp $(OUT)/wcs/*.json $(FUGUE)/priv/color/wcs/ 2>/dev/null || true
