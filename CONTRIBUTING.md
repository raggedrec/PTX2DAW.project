# Contributing to pt2dawproject

Thanks for wanting to extend this. The project is deliberately small and
layered so you can work on one stage without understanding the others.

## Architecture

```
.ptx ──[ src/ptdump_json ]──> JSON ──[ src/ptx2dawproject.py ]──> .dawproject
        (C++, vendored                  (Python, stdlib only)
         zamaudio/ptformat)
                                  └──[ src/validate_dawproject.py ]── checks
```

- **`src/ptformat_vendor/`** — unmodified `zamaudio/ptformat` (LGPL-2.1). This
  is the binary `.ptx` parser. Don't hand-edit it; to update, drop in a fresh
  upstream copy (see `THIRD_PARTY_NOTICES.md`).
- **`src/ptdump_json.cc`** — thin C++ CLI that links libptformat and prints the
  parsed session as JSON. The boundary between C++ and Python is this JSON, so
  most contributions never touch C++.
- **`src/ptx2dawproject.py`** — the mapping layer. Reads the JSON, applies the
  ticks-timebase correction, and writes DAWproject XML + media into the zip.
- **`src/validate_dawproject.py`** — schema + structural validation of output.
- **`schema/`** — vendored DAWproject XSDs used for validation.

## The JSON contract

`ptdump_json` emits one object with these arrays. If you change the C++ output,
update `ptx2dawproject.py` and the fixture together.

```jsonc
{
  "version": 12, "sessionrate": 48000, "path": "...",
  "audiofiles": [ {"index", "filename", "posabsolute", "length"} ],
  "regions":    [ {"index", "name", "startpos", "sampleoffset", "length",
                   "wav_index", "wav_filename"} ],
  "tracks":     [ {"track_index", "track_name", "playlist",
                   "region_index", "region_name", "startpos",
                   "sampleoffset", "length", "wav_index", "wav_filename"} ],
  "midiregions":[ {"index", "name", "startpos", "length",
                   "notes": [ {"pos","length","note","velocity"} ]} ],
  "miditracks": [ {"track_index", "track_name", "region_index", "startpos"} ]
}
```

`tracks` is a *flat list of placements*: one entry per region instance on a
track, so a track with N clips appears N times. All positions/lengths are in
native session samples (the extractor forces ptformat's rate factor to 1.0),
**except** tick-based track placements — see below.

## The one sharp edge: ticks-timebase tracks

Pro Tools tracks are either Sample-based or Tick-based. ptformat decodes
sample-based placements correctly but mis-reads tick-based ones (it reports
positions in the billions). `ptx2dawproject.py` detects these
(`startpos > 2^31`) and reconstructs them:

```
ticks   = (raw_startpos - (ZERO_TICKS mod 2^32)) mod 2^32   # ZERO_TICKS = 0xE8D4A51000
beats   = ticks / 960000
seconds = beats * 60 / tempo
```

Full derivation and evidence are in `docs/01_research_findings.md` §7. If you
touch position handling, keep `tests/fixture_session.json`'s tick case passing.

## Good first issues / where to expand

These are the documented v1 gaps, roughly easiest-first:

1. **Stereo track merging** — ptformat models PT stereo tracks as two mono
   tracks (e.g. `Audio 1` twice). Detect L/R pairs and emit one stereo
   DAWproject track. Pure Python, no C++ needed.
2. **Fades / crossfades** — DAWproject `Clip` has `fadeInTime`/`fadeOutTime`.
   ptformat drops fade regions today; surfacing them needs C++ work.
3. **MIDI** — the JSON already carries `midiregions`/`miditracks` with note
   events; map them to DAWproject `Notes`/`Note` (note positions are tick-based
   too — reuse the §7 math).
4. **Tempo map** — ptformat exposes no tempo; flat tempo is user-supplied.
   Parsing the tempo track would make tick-based placement automatic.
5. **Folder/group tracks** — PT10–12 group hierarchy isn't exposed by
   ptformat; this needs reverse-engineering in the C++ layer.
6. **Channel/mixer data, plugin state, automation** — larger efforts; see
   `docs/02_architecture_and_scope.md`.

## Development

```bash
make build     # compile ptdump_json
make test      # run the end-to-end test (no .ptx needed)
make convert PTX="my.ptx" OUT=my.dawproject TEMPO=120
```

Requirements: a C++ compiler (`c++`/`clang++`/`g++`) and Python 3 (standard
library only — no pip installs). `xmllint` is optional; if present, the
validator also checks output against the XSDs.

## PR checklist

- `make test` passes.
- If you changed the JSON shape, the fixture and converter are updated together.
- New behavior is covered by an assertion in `tests/test_convert.py`.
- Scope/limitation changes are reflected in `README.md` and `docs/`.
- Don't commit `.ptx` sessions or generated `.dawproject` files (see
  `.gitignore`); don't hand-edit `src/ptformat_vendor/`.
