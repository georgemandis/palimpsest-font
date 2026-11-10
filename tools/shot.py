#!/usr/bin/env python
"""Screenshot a built page with headless Chrome.

    python tools/shot.py build/ishmael/index.html build/ishmael/shot.png [width] [height]

Chrome is found via $CHROME, else Playwright's cached Chromium.
"""
import glob
import os
import subprocess
import sys
from pathlib import Path


def chrome() -> str:
    if os.environ.get("CHROME"):
        return os.environ["CHROME"]
    hits = sorted(glob.glob(os.path.expanduser("~/.cache/ms-playwright/chromium-*/chrome-linux*/chrome")))
    if not hits:
        sys.exit("no Chrome: set $CHROME or `npx playwright install chromium`")
    return hits[-1]


def main():
    page, out = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve()
    w = sys.argv[3] if len(sys.argv) > 3 else "900"
    h = sys.argv[4] if len(sys.argv) > 4 else "1400"
    subprocess.run([chrome(), "--headless=new", "--no-sandbox", "--disable-gpu", "--hide-scrollbars",
                    f"--window-size={w},{h}", "--timeout=6000", f"--screenshot={out}", page.as_uri()],
                   check=True, stderr=subprocess.DEVNULL)
    print(out)


if __name__ == "__main__":
    main()
