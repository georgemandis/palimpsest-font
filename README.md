# Palimpsest

A font that draws one document over another. You give the generator two
texts. Document A goes in the page: it is what copy and paste, find-in-page,
search engines, screen readers and anything else that reads *text* will see.
Document B is what a human sees once the font loads. The two can be
completely unrelated.

    the page contains:   Quarterly operations update for the regional
                         facilities team. Thank you to everyone who ...

    the reader sees:     Call me Ishmael. Some years ago—never mind how
                         long precisely—having little or no money in ...

Select all and copy and you get the memo. Open the page in a browser and
you read Moby-Dick.

    make setup
    python tools/palimpsest.py --a samples/memo.txt --b samples/ishmael.txt --out build/ishmael

That writes the font (TTF, WOFF, WOFF2), a self-contained `index.html` with
the font embedded and A in the DOM, and `lines.json`, which `tools/check.py`
uses to shape every line through HarfBuzz and confirm it spells B.

## How it works

A font can't count. There is no rule that says "the 1,047th word of the
document", because shaping engines only see a run of text at a time, and a
run never crosses a hard line break. So the generator does the typesetting
itself:

1. B is broken into lines of at most `--width` characters (default 60).
2. A is poured into exactly as many lines, each roughly as long as its B
   line in proportion, so a reader without the font sees ordinary prose
   rather than a poem. No A line may exceed 64 characters, because HarfBuzz
   will not match a longer ligature.
3. Every A line must be unique, since each is a rule. Duplicates are fixed
   by shifting a word across the boundary.
4. The font gets two lookups in `rlig`, the feature nothing switches off.
   One ligature rule per line collapses the whole A line into an empty glyph;
   one multiple-substitution rule per line expands that glyph into the
   letters of the B line. IBM Plex Serif's own substitutions are removed
   first so its fi/fl ligatures can't alter A before the rules see it.
5. The page puts each line in its own `white-space: nowrap` block, so a
   shaping run is exactly one line and exactly one rule, in every browser.
   The font size is `min(22px, column / widest-line)`, computed from the B
   lines' advance widths, so nothing ever wraps on a narrow screen.

The font is specific to the pair of documents. B lives entirely inside its
substitution table, so anyone who opens the font can read B straight out of
it. This is hiding in plain sight, not cryptography. It is a sibling of
[Cipher](https://github.com/georgemandis/cipher-font), where the font is the
key, built on the machinery of
[Chaos Serif](https://github.com/georgemandis/chaos-font).

Who sees what:

- A: copy and paste, search, find-in-page, translation, the accessibility
  tree and screen readers, and any bot that reads the text.
- B: a human reading the page, and any bot that works from screenshots.
- Without the font (it failed to load, or the text was pasted elsewhere):
  A, laid out in B's line structure.

## Options

    --width N        characters per B line (default 60)
    --keep-lines     keep B's own line breaks (verse)
    --style Bold     any Plex Serif style; default Regular
    --size 22        font size in px at full column width
    --title ...      page title; default is the first words of A
    --lang en        the page's lang attribute (it describes A)
    --no-subset      keep Plex's whole character set instead of the glyphs used

A has to be long enough to give every B line at least one word, and short
enough that no line passes 64 characters: roughly between one word and ten
words per B line. The generator says which.

## Build

    make setup       # venv, pip install, download IBM Plex Serif into vendor/
    make build       # the sample: a facilities memo over Moby-Dick
    make test        # shape every line with HarfBuzz and check it spells B
    make shot        # headless-Chrome screenshot of the sample

## Licence

The fonts are derived from IBM Plex Serif and are released under the SIL
Open Font License 1.1 (see `LICENSE-PLEX.txt`). The sample B text is Herman
Melville, 1851, public domain. The sample A text is a memo nobody will miss.
Everything else here is MIT.
