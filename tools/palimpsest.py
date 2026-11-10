#!/usr/bin/env python
"""Palimpsest: a font that draws one document over another.

    python tools/palimpsest.py --a samples/memo.txt --b samples/ishmael.txt --out build/ishmael

Document A is the text that actually goes in the page: what copy and paste,
find-in-page, search engines, screen readers and anything else that reads
text will see. Document B is what a human sees once the font loads. The
font maps every line of A to the corresponding line of B.

How: browsers shape text one run at a time, and a run never crosses a hard
line break, so the tool does the typesetting itself. It breaks B into lines
that look right, pours A into the same number of lines, makes sure no two A
lines are identical, and then writes one ligature rule per line (the whole A
line collapses to an empty glyph) and one multiple-substitution rule per
line (the empty glyph expands into the letters of the B line). Each line is
an unbreakable block in the page, so a shaping run is exactly one line and
exactly one rule. The rules live in `rlig`, which nothing turns off.

Output: the font (TTF, WOFF, WOFF2), a self-contained index.html with the
font embedded and A in the DOM, and lines.json for tools/check.py.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import html
import json
import re
import sys
from pathlib import Path

from fontTools import subset
from fontTools.ttLib import TTFont

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fontkit import PLEX_FAMILY, ROOT, FontKit, base_font_path, export, rename  # noqa: E402

VERSION = "0.1"
MAX_RUN = 64  # HarfBuzz will not match a ligature longer than 64 glyphs, so no A line may exceed it
BASIC = set(range(0x20, 0x7F)) | set(range(0xA0, 0x100))  # always kept in the font


# ---- typesetting -------------------------------------------------------------

def paragraphs(text: str, keep_lines: bool = False) -> list[list[str]]:
    """Blank-line separated paragraphs. Inside a paragraph, line breaks are
    spaces (prose) unless keep_lines (verse), and whitespace is collapsed."""
    out = []
    for block in re.split(r"\n\s*\n", text.strip()):
        if keep_lines:
            lines = [re.sub(r"\s+", " ", l).strip() for l in block.splitlines()]
            out.append([l for l in lines if l])
        else:
            out.append([re.sub(r"\s+", " ", block).strip()])
    return [p for p in out if p]


def break_lines(text: str, width: int) -> list[str]:
    """Greedy line breaking at spaces to at most `width` characters."""
    lines, cur = [], ""
    for word in text.split(" "):
        if cur and len(cur) + 1 + len(word) > width:
            lines.append(cur)
            cur = word
        else:
            cur = f"{cur} {word}" if cur else word
    if cur:
        lines.append(cur)
    return lines


def set_b(text: str, width: int, keep_lines: bool) -> list[list[str]]:
    """B as paragraphs of lines."""
    out = []
    for par in paragraphs(text, keep_lines):
        lines = []
        for chunk in par:
            lines += break_lines(chunk, width) if not keep_lines else [chunk]
        out.append(lines)
    return out


def pour_a(text: str, b_lines: list[str]) -> list[str]:
    """Pour A's words into as many lines as B has, each roughly as long as its
    B line in proportion (so a reader without the font sees ordinary prose,
    not a poem), and never longer than MAX_RUN characters. Every line gets
    at least one word."""
    words = re.sub(r"\s+", " ", text).strip().split(" ")
    n = len(b_lines)
    if len(words) < n:
        raise SystemExit(f"A is too short: B sets as {n} lines, so A needs at least {n} words (it has {len(words)}).")
    long = [w for w in words if len(w) > MAX_RUN]
    if long:
        raise SystemExit(f"A has a word longer than {MAX_RUN} characters: {long[0]!r}")
    ratio = len(" ".join(words)) / max(1, sum(len(b) for b in b_lines))
    lines, i = [], 0
    for k, b in enumerate(b_lines):
        target = min(MAX_RUN, len(b) * ratio)
        cur = [words[i]]
        i += 1
        # never leave fewer words than lines still to fill
        while i < len(words) and len(words) - i > n - k - 1 and len(" ".join(cur)) + 1 + len(words[i]) <= target:
            cur.append(words[i])
            i += 1
        lines.append(" ".join(cur))
    # Leftover words go wherever there is room, from the end backwards.
    for k in range(n - 1, -1, -1):
        while i < len(words) and len(lines[k]) + 1 + len(words[i]) <= MAX_RUN:
            lines[k] += " " + words[i]
            i += 1
    if i < len(words):
        raise SystemExit(f"A is too long: B sets as {n} lines and an A line can hold at most {MAX_RUN} characters, "
                         f"so A can be about {n * MAX_RUN // 6} words; it has {len(words)}. Shorten A or lower --width for B.")
    return lines


def uniquify(lines: list[str]) -> list[str]:
    """No two A lines may be identical (one rule per line), and a line must
    be at least two characters (a ligature needs two components). Fix by
    shifting words across line boundaries."""
    lines = list(lines)
    for _ in range(10 * len(lines) + 10):
        bad = None
        seen: dict[str, int] = {}
        for i, l in enumerate(lines):
            if len(l) < 2 or l in seen:
                bad = i
                break
            seen[l] = i
        if bad is None:
            return lines
        i = bad
        nxt = i + 1 < len(lines)
        if nxt and len(lines[i + 1].split(" ")) > 1 and len(lines[i]) + 1 + len(lines[i + 1].split(" ")[0]) <= MAX_RUN:
            w, rest = lines[i + 1].split(" ", 1)  # pull the next line's first word
            lines[i], lines[i + 1] = lines[i] + " " + w, rest
        elif i > 0 and len(lines[i - 1].split(" ")) > 1 and len(lines[i]) + 1 + len(lines[i - 1].rsplit(" ", 1)[1]) <= MAX_RUN:
            rest, w = lines[i - 1].rsplit(" ", 1)  # or the previous line's last word
            lines[i - 1], lines[i] = rest, w + " " + lines[i]
        elif nxt:  # swap with the next line and hope
            lines[i], lines[i + 1] = lines[i + 1], lines[i]
        else:
            break
    raise SystemExit("could not make every A line unique; A is too repetitive. Vary it a little.")


# ---- the font ----------------------------------------------------------------

def fingerprint(a: str, b: str) -> str:
    return hashlib.sha256(("palimpsest:" + a + "\0" + b).encode()).hexdigest()[:6]


def build_font(a_lines: list[str], b_lines: list[str], style: str, fp: str, out_dir: Path,
               do_subset: bool = True) -> tuple[list[Path], float]:
    """Returns the exported paths and the widest B line in ems."""
    font = TTFont(base_font_path("serif", style))
    cmap = font.getBestCmap()
    chars = set("".join(a_lines) + "".join(b_lines)) - {" "}
    missing = sorted(c for c in chars if ord(c) not in cmap)
    if missing:
        raise SystemExit("no glyph in IBM Plex Serif for: " + " ".join(f"{c!r} U+{ord(c):04X}" for c in missing))
    if do_subset:
        opts = subset.Options(layout_features=["kern", "mark", "mkmk"], notdef_outline=True,
                              name_IDs="*", name_legacy=True, glyph_names=True)
        sub = subset.Subsetter(opts)
        sub.populate(unicodes=sorted(BASIC | {ord(c) for c in chars}))
        sub.subset(font)
        cmap = font.getBestCmap()
    if "GSUB" in font:
        del font["GSUB"]  # Plex's fi/fl ligatures and friends must not touch A before our rules see it

    kit = FontKit(font)

    def g(ch: str) -> str:
        return "\\" + ("space" if ch == " " else cmap[ord(ch)])

    lig, expand, expand1 = [], [], []
    for i, (a, b) in enumerate(zip(a_lines, b_lines)):
        name = f"pal.{i}"
        kit.add_empty(name, 0)
        lig.append(f"sub {' '.join(g(c) for c in a)} by \\{name};")
        (expand if len(b) > 1 else expand1).append(f"sub \\{name} by {' '.join(g(c) for c in b)};")
    nl = "\n  "
    singles = f"lookup expand1 useExtension {{{nl}{nl.join(expand1)}\n}} expand1;" if expand1 else ""
    kit.add_fea(f"""
languagesystem DFLT dflt;
languagesystem latn dflt;

lookup lines useExtension {{
  {nl.join(lig)}
}} lines;

lookup expand useExtension {{
  {nl.join(expand)}
}} expand;

{singles}

feature rlig {{
  lookup lines;
  lookup expand;
{"  lookup expand1;" if expand1 else ""}
}} rlig;
""")
    kit.finalize()
    hmtx = font["hmtx"]
    upm = font["head"].unitsPerEm
    widest = max(sum(hmtx[g(c)[1:]][0] for c in b) for b in b_lines) / upm
    stem = rename(font, f"Palimpsest {fp}", style, PLEX_FAMILY["serif"], VERSION)
    return export(font, out_dir, stem), widest


# ---- the page ----------------------------------------------------------------

def write_page(out_dir: Path, woff2: Path, a_pars: list[list[str]], fp: str, title: str,
               widest_em: float, size_px: int, lang: str):
    data = base64.b64encode(woff2.read_bytes()).decode()
    body = "\n".join(
        "<div class=p>\n" + "\n".join(f"<div class=l>{html.escape(l)}</div>" for l in par) + "\n</div>"
        for par in a_pars)
    # The widest B line must fit the column: font-size <= column width / widest_em.
    page = f"""<!doctype html>
<html lang="{html.escape(lang)}">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(title)}</title>
<style>
@font-face {{ font-family: "Palimpsest {fp}"; src: url(data:font/woff2;base64,{data}) format("woff2"); font-display: block; }}
html, body {{ margin: 0; background: #fff; color: #222; }}
main {{ max-width: {widest_em * size_px / 16:.2f}rem; margin: 3rem auto; padding: 0 1rem;
  font-family: "Palimpsest {fp}", Georgia, serif; line-height: 1.5;
  font-size: min({size_px}px, calc((100vw - 2rem) / {widest_em:.4f})); }}
.p {{ margin: 0 0 1em; }}
.l {{ white-space: nowrap; }}
</style>
<main>
{body}
</main>
</html>
"""
    (out_dir / "index.html").write_text(page)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--a", required=True, type=Path, help="document A: the text the page really contains")
    ap.add_argument("--b", required=True, type=Path, help="document B: the text a human sees")
    ap.add_argument("--out", type=Path, default=None, help="output dir (default build/<B's stem>)")
    ap.add_argument("--width", type=int, default=60, help="characters per line of B (default 60)")
    ap.add_argument("--keep-lines", action="store_true", help="keep B's own line breaks (verse)")
    ap.add_argument("--style", default="Regular", help="Plex Serif style (default Regular)")
    ap.add_argument("--size", type=int, default=22, help="font size in px at full width (default 22)")
    ap.add_argument("--title", default=None, help="page title (default: first words of A)")
    ap.add_argument("--lang", default="en")
    ap.add_argument("--no-subset", action="store_true", help="keep the whole Plex character set")
    args = ap.parse_args()

    a_text = args.a.read_text()
    b_text = args.b.read_text()
    b_pars = set_b(b_text, args.width, args.keep_lines)
    b_lines = [l for p in b_pars for l in p]
    a_lines = uniquify(pour_a(a_text, b_lines))
    # A's lines take B's paragraph structure, so the page's blocks line up.
    a_pars, i = [], 0
    for p in b_pars:
        a_pars.append(a_lines[i:i + len(p)])
        i += len(p)

    fp = fingerprint("\n".join(a_lines), "\n".join(b_lines))
    out_dir = (args.out or ROOT / "build" / args.b.stem).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    paths, widest = build_font(a_lines, b_lines, args.style, fp, out_dir, not args.no_subset)
    woff2 = next(p for p in paths if p.suffix == ".woff2")
    title = args.title or " ".join(a_text.split()[:6])
    write_page(out_dir, woff2, a_pars, fp, title, widest, args.size, args.lang)
    (out_dir / "lines.json").write_text(json.dumps(
        {"fingerprint": fp, "font": paths[0].name, "lines": [{"a": a, "b": b} for a, b in zip(a_lines, b_lines)]},
        indent=1, ensure_ascii=False))

    print(f"Palimpsest {fp}: {len(b_lines)} lines in {len(b_pars)} paragraphs; "
          f"B {len(b_text.split())} words over A {len(a_text.split())} words; widest line {widest:.1f} em")
    for p in paths + [out_dir / "index.html"]:
        shown = p.relative_to(ROOT) if p.is_relative_to(ROOT) else p
        print(f"  {shown}  {p.stat().st_size / 1024:,.1f} KB")


if __name__ == "__main__":
    main()
