![CI](https://github.com/raggedrec/PTX2DAW.project/actions/workflows/ci.yml/badge.svg)
# pt2dawproject — Pro Tools session → DAWproject converter

Reads an Avid Pro Tools session (`.ptx`) and exports it to
[DAWproject](https://github.com/bitwig/dawproject), the open, vendor-neutral
DAW interchange format from Bitwig. In the spirit of
[DawVert](https://github.com/DawVert/DawVert), but with DAWproject as the
target format.

Direction of travel: **PT → DAWproject (read-only on the PT side).** Writing a
`.ptx` Pro Tools will open is a much harder, separate problem — see
`docs/02_architecture_and_scope.md`.

## Status: working v1

The converter runs end to end and produces a schema-valid `.dawproject`. It was
developed and verified against a real Pro Tools 12 / 48 kHz session
(**55 tracks, 408 clips, all clip positions within the session bounds**,
validating against Bitwig's `Project.xsd`/`MetaData.xsd`). That session is a
personal music project and is **not bundled** — bring your own `.ptx`. The
automated tests run against a small synthetic fixture instead (see
[Testing](#testing)).

What it maps today:
- Audio tracks (names + order)
- Audio regions → DAWproject `Clip` + `Audio`, with sample-accurate
  position / length / source-offset
- **Ticks-timebase tracks** — Pro Tools stores positions on tick-based tracks
  differently; libptformat mis-reads them. We detect and correct these (see
  `docs/01_research_findings.md` §7). Tempo-dependent, so pass `--tempo`.
- Referenced source audio copied into the `.dawproject` zip's `media/` folder
  (when the audio is found next to the session)

Explicitly out of scope for v1 (see `docs/02_architecture_and_scope.md`):
MIDI, automation, plugin state, fades/crossfades, ARA/Melodyne data, tempo
maps (flat tempo only), and folder/group tracks (libptformat doesn't expose
PT10–12 group hierarchy).

## Quick start

```bash
# 1. build the JSON extractor (links against vendored zamaudio/ptformat)
make build

# 2. convert a session (bring your own .ptx)
python3 src/ptx2dawproject.py "My Session.ptx" out.dawproject --tempo 120

# 3. validate the result (schema + structural checks; no flags needed)
python3 src/validate_dawproject.py out.dawproject
```

Requirements: a C++ compiler (`c++`/`clang++`/`g++`) and Python 3 — standard
library only, no `pip install`. `xmllint` is optional (enables XSD validation).

The converter looks for the session's audio in `<session folder>/Audio Files/`
(add more locations with `--audio-dir`). It still emits a complete, valid
project when audio isn't present — clips just reference `media/<file>` without
embedded data. Pass `--tempo` so ticks-timebase tracks land correctly (the
session name often states the BPM); without it, 120 is assumed with a warning.

## Testing

No `.ptx` is needed to run the suite — it converts a synthetic fixture
(`tests/fixture_session.json`, the format `ptdump_json` emits) that exercises
sample-based tracks, a ticks-timebase track, and edge cases, then validates the
output:

```bash
make test
```

CI runs the same on every push (`.github/workflows/ci.yml`).

## How it works

```
.ptx ──[ src/ptdump_json ]──> JSON ──[ src/ptx2dawproject.py ]──> .dawproject
        (C++, vendored                  (mapping + ticks-timebase
         zamaudio/ptformat)              correction + media bundling)
```

1. `src/ptdump_json` (C++) links the vendored `libptformat` and dumps the
   parsed tracks/regions/audiofiles as JSON, in native session samples. It
   does a two-pass load so positions come out unscaled regardless of target
   rate.
2. `src/ptx2dawproject.py` maps that JSON onto the DAWproject XML schema,
   corrects ticks-timebase placements, and writes the zip.
3. `src/validate_dawproject.py` checks the output against the vendored XSDs
   and verifies track ID/IDREF integrity and media references.

## Layout

```
pt2dawproject/
├── README.md
├── LICENSE                            <- MIT (original code)
├── THIRD_PARTY_NOTICES.md             <- ptformat (LGPL-2.1) + dawproject XSD provenance
├── CONTRIBUTING.md                    <- architecture, JSON contract, where to expand
├── Makefile                           <- build / test / convert convenience targets
├── .github/workflows/ci.yml           <- builds + runs the test suite on every push
├── docs/
│   ├── 01_research_findings.md        <- confirmed .ptx format facts + ticks-timebase finding
│   ├── 02_architecture_and_scope.md   <- plan, scope, read vs write
│   └── 03_next_steps_networked.md     <- original bring-up steps (now done)
├── research/                          <- archived community format notes
├── schema/
│   ├── Project.xsd                    <- vendored from bitwig/dawproject (for validation)
│   └── MetaData.xsd
├── src/
│   ├── Makefile                       <- builds ptdump_json
│   ├── ptdump_json.cc                 <- C++ JSON extractor (uses libptformat)
│   ├── ptformat_vendor/               <- vendored zamaudio/ptformat (LGPL-2.1)
│   ├── ptx2dawproject.py              <- the converter
│   ├── validate_dawproject.py         <- output validator
│   └── ptblocks.py                    <- original standalone block-walker (kept for reference)
├── tests/
│   ├── fixture_session.json           <- synthetic ptdump_json output (no real .ptx needed)
│   └── test_convert.py                <- end-to-end test
└── test_data/                         <- empty; drop your own .ptx here (see its README)
```

## License

MIT for the original pt2dawproject code (see `LICENSE`). The bundled
`src/ptformat_vendor/` is an unmodified copy of
[zamaudio/ptformat](https://github.com/zamaudio/ptformat), which stays
**LGPL-2.1** (`src/ptformat_vendor/COPYING.LESSER`). The `schema/` XSDs come
from [bitwig/dawproject](https://github.com/bitwig/dawproject) (MIT). Full
details and redistribution notes in `THIRD_PARTY_NOTICES.md`.

## Contributing

See `CONTRIBUTING.md` — it documents the architecture, the JSON contract
between the C++ and Python stages, the ticks-timebase math, and a
roughly-easiest-first list of where to expand (stereo merging, fades, MIDI,
tempo maps, group tracks).
