#!/usr/bin/env python
"""Shape every A line of a build through HarfBuzz and check it spells the B line.

    python tools/check.py build/ishmael
"""
import json
import sys
from pathlib import Path

import uharfbuzz as hb
from fontTools.ttLib import TTFont


def speller(font_path: Path):
    tt = TTFont(font_path)
    rev = {}
    for cp, name in tt.getBestCmap().items():
        rev.setdefault(name, chr(cp))
    font = hb.Font(hb.Face(hb.Blob.from_file_path(str(font_path))))

    def spell(text: str) -> str:
        buf = hb.Buffer()
        buf.add_str(text)
        buf.guess_segment_properties()
        hb.shape(font, buf)
        return "".join(rev.get(font.get_glyph_name(i.codepoint), f"<{font.get_glyph_name(i.codepoint)}>")
                       for i in buf.glyph_infos)
    return spell


def main():
    build = Path(sys.argv[1])
    meta = json.loads((build / "lines.json").read_text())
    spell = speller(build / meta["font"])
    bad = 0
    for i, line in enumerate(meta["lines"]):
        got = spell(line["a"])
        if got != line["b"]:
            bad += 1
            print(f"FAIL line {i}: {line['a']!r}\n  -> {got!r}\n  want {line['b']!r}")
    # A line on its own must not be mistaken for anything: a fragment of A,
    # or ordinary text, shapes as itself.
    probes = [meta["lines"][0]["a"].split(" ")[0], "Call me Ishmael.", meta["lines"][-1]["a"][:-1] or "x"]
    for p in probes:
        got = spell(p)
        if got != p and not any(p == l["a"] for l in meta["lines"]):
            bad += 1
            print(f"FAIL probe {p!r} -> {got!r}")
    n = len(meta["lines"])
    print(f"Palimpsest {meta['fingerprint']}: {n - bad}/{n} lines spell their B line" + (", probes ok" if not bad else ""))
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
