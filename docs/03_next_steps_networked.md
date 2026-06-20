# Next steps on a network-connected machine

> **STATUS: COMPLETED.** All steps below were carried out. ptformat is
> vendored and built (`src/ptdump_json`), the mapping layer
> (`src/ptx2dawproject.py`) and validator (`src/validate_dawproject.py`) work
> end to end against `test_data/session.ptx`, and the output validates
> against the vendored DAWproject schema. See `README.md` for usage and
> `docs/01_research_findings.md` §6–8 for what was learned (notably the
> ticks-timebase fix). This file is kept as a record of the bring-up plan.

Do these in order. Each step has a clear "done when" so you know when to
move on.

## Step 1 — Get the real ptformat source

```bash
git clone https://github.com/zamaudio/ptformat.git
cd ptformat
make
```

Done when: `ptftool`, `ptunxor`, and `ptgenmissing` binaries exist.

If the build fails on missing deps, it's a small, dependency-light C++
project (LGPL-2.1) — check `Makefile` and `README.md` in the repo for
specifics; nothing exotic expected.

## Step 2 — Run it against the test session

```bash
./ptftool "../pt2dawproject/test_data/session.ptx"
```

This should print:
- PT version and session sample rate
- Counts of wavs / regions / active regions
- A list of audio files with offsets and lengths

**Save this output** — it's ground truth. Compare it against what
`src/ptblocks.py` found independently (20 track/channel names: FX Folder,
Reverb Return, Delay Return, DRUMS, BASS, GTRS, KEYS, VOCALS A, VOCALS BV,
Mix Bus, Click, KICK, SNARE, TOM, PERC, PERC 2, ACO.dup1, and others — see
`docs/01_research_findings.md` §4.2 for the full confirmed list).

Also try it against the backup session for comparison:
```bash
./ptftool "../pt2dawproject/test_data/session.bak.000.ptx"
```

## Step 3 — Dump the de-obfuscated bytes and resolve the unknown ~2MB region

```bash
./ptunxor "../pt2dawproject/test_data/session.ptx" > unxored.bin
```

Compare `unxored.bin` against the original file:
```bash
cmp -l "../pt2dawproject/test_data/session.ptx" unxored.bin | head
```

- If they're byte-identical: confirms our finding that this session needed
  no XOR/decrypt pass, and the unexplained ~2MB region
  (`01_research_findings.md` §4.3) is NOT obfuscated — it's encoded some
  other way that `ptformat.cc`'s explicit struct-parsing code understands
  but the generic `0x5a`-block-walker doesn't. Go read `ptformat.cc`'s
  region/source-parsing functions directly (look for functions with names
  like `parseaudio`, `parse_three_point`, anything handling content types
  around `0x1004`/`0x0410`/`0x5210`/`0x4f10` per the old wiki notes) and
  port that logic into `src/ptblocks.py` or directly into the new C++ tool.
- If they differ: the XOR layer IS active, figure out where it starts/ends
  by diffing, then check which `unxorN()` function in `ptformat.cc`
  produced that transform and reuse it.

## Step 4 — Get ptformat's actual parsed struct data, not just ptftool's printout

`ptftool.cc` only prints a summary. Modify it (or write a new small CLI)
to dump full track/region/source data as JSON — sample-accurate region
start/length/offset, fade info, source file paths, track order — since
that's what the actual DAWproject mapping layer will need. Use
`ptf.tracks()`, `ptf.regions()`, `ptf.audiofiles()` (see `ptftool.cc` for
the accessor names) as the API surface.

Done when: you have a JSON (or similar) dump of `session.ptx`'s full
track/region/source structure that a separate program could consume
without needing to know anything about the `.ptx` binary format.

## Step 5 — Pull the actual DAWproject XML schema/examples

```bash
git clone https://github.com/bitwig/dawproject.git
```

Look at:
- `Schema/` or equivalent for the XSD/format definition
- Any example `.dawproject` files in the repo for ground truth on structure
- The Java reference implementation (if present) for how Bitwig itself
  reads/writes the format — useful for confirming nuances (e.g. how audio
  paths inside `media/` are referenced from `Clip`/`Audio` XML elements)

## Step 6 — Build the actual mapping layer

Once steps 1–5 are done, you have everything needed to write the real
`ptx2dawproject` tool per the architecture in
`docs/02_architecture_and_scope.md`. Start with:
- Track names + order → DAWproject `Track` elements
- Audio regions (position, length, source file) → `Clip` + `Audio`
  elements
- Copy referenced audio files into the output `.dawproject` zip's `media/`
  folder
- Validate the result opens in Bitwig (free trial available) or against
  the DAWproject schema

Defer MIDI, automation, plugin state, fades, and ARA/Melodyne data to a
v2 — see scope notes in `02_architecture_and_scope.md`.
