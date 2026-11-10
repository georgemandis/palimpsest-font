PY := .venv/bin/python

.PHONY: all setup fetch build test shot clean

all: build test

setup:
	python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
	./scripts/fetch-plex.sh

fetch:
	./scripts/fetch-plex.sh

# The sample: the page says a facilities memo, the reader sees Moby-Dick.
build:
	$(PY) tools/palimpsest.py --a samples/memo.txt --b samples/ishmael.txt --out build/ishmael --title "Quarterly operations update"

test:
	$(PY) tools/check.py build/ishmael

# Headless Chrome screenshot of the sample page. Chrome via $$CHROME or Playwright's cache.
shot:
	$(PY) tools/shot.py build/ishmael/index.html build/ishmael/shot.png

clean:
	rm -rf build
