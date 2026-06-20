# Architecture and scope

## Why this splits into two very different halves

### Reading PT → DAWproject: feasible, reuses existing work

`zamaudio/ptformat` (LGPL-2.1, C++) already:
- Decrypts/de-obfuscates the session (version-conditional XOR pass)
- Walks the resulting block tree
- Extracts tracks, audio sources, audio regions
- For PT8+, also extracts MIDI chunks/regions/tracks and note events

Known gaps in `ptformat` itself (per its own README):
- PT10–12: region **groups** aren't parsed ("No groups" in the support
  table)
- Compound MIDI/Audio regions (PT10+) are an open TODO
- It is **read-only**. There is no writer anywhere in the open-source
  ecosystem, because nobody has reverse-engineered enough of the format to
  safely round-trip and have Pro Tools still open the result.

Plan: link against (or port the relevant logic from) `ptformat`, walk its
in-memory track/region/source model, and map that onto the DAWproject XML
schema (`Project`, `Lanes`, `Track`, `Clips`, `Audio`, `Warps`, etc.), then
copy the referenced audio into the `.dawproject` zip's `media/` folder.

This is the part worth building. It's a genuinely useful tool even if it
only ever goes one direction.

### Writing DAWproject → PT: hard, possibly not worth pursuing initially

Avid has no public spec and no incentive to publish one — unlike Bitwig,
who designed DAWproject specifically to be open. Every byte of `.ptx`
structure that's understood today is reverse-engineered by volunteers
hex-diffing real session files. Getting from "valid-looking bytes" to "Pro
Tools opens this without complaint or corruption" requires extensive
trial-and-error against real PT installs across versions — something an
open-source project without inside knowledge struggles to do safely.

Recommendation: **scope this out of v1 entirely**, or at most attempt a
deliberately minimal, clearly-labeled "experimental" writer later once the
reader is solid and you have access to a real Pro Tools install to test
round-trips against.

## Proposed architecture (mirrors DawVert's design, swaps in DAWproject as the intermediate format)

DawVert's whole design: every DAW gets an importer to a common
intermediate representation, and an exporter from it. DAWproject is one of
DawVert's many exporter targets already. For this project, treat
**DAWproject itself as the target/intermediate format** rather than
inventing a new one — it's already a documented, vendor-neutral XML-in-zip
schema designed for exactly this purpose, maintained by Bitwig:
https://github.com/bitwig/dawproject

```
┌─────────────┐     ┌──────────────────┐     ┌──────────────────┐
│  .ptx file   │ --> │  ptformat (C++)   │ --> │  PT→DAWproject    │ --> .dawproject
│ (binary,     │     │  decrypt + parse  │     │  mapping layer    │     (zip + XML)
│  undocumented)│    │  → track/region/  │     │  (new code,       │
│              │     │    source structs │     │  this project)    │
└─────────────┘     └──────────────────┘     └──────────────────┘
                                                       │
                                                       v
                                          copy referenced audio files
                                          into media/ folder of the
                                          .dawproject zip
```

Concretely:
1. `ptformat` (vendored or linked as a library) parses the `.ptx` into its
   existing C++ structs: tracks, audio regions, audio sources (with
   sample rate/length/channel info), and for PT8+, MIDI regions/notes.
2. A new mapping layer (the actual deliverable of this project) walks those
   structs and emits DAWproject's XML:
   - `Project` root
   - `Transport` (tempo — note `ptformat` may not expose tempo map; check)
   - `Lanes` / `Track` per PT track
   - `Clips` / `Audio` per PT region, pointing at relative paths into
     `media/`
   - Skip plugin state entirely for v1 (DAWproject supports storing full
     plugin state, but PT plugin chunk formats are a whole separate
     reverse-engineering problem — not worth conflating with the
     audio/track/region MVP)
3. CLI tool: `ptx2dawproject input.ptx output.dawproject`

## What "v1 done" looks like

- Input: a real-world `.ptx` session (use `test_data/session.ptx` as the
  benchmark)
- Output: a `.dawproject` file that:
  - Opens in Bitwig (or validates against the DAWproject XML schema/spec)
  - Has the correct track names and count
  - Has audio regions in roughly the correct timeline positions
  - References the correct audio files (copied alongside)
- Explicitly out of scope for v1: MIDI, automation, plugin state, ARA/Melodyne
  data, fades/crossfades, groups, tempo changes (flat tempo only)

## Open questions to resolve once ptformat is built and run against our test file

1. What PT version produced `session.ptx`? (`ptftool` prints `ptf.version()`)
2. Does `ptftool`'s region/track dump line up with the 20 track names we
   already extracted via the block walker? (sanity check our independent
   parse against ptformat's authoritative one)
3. What's actually in the ~2MB opaque region documented in
   `01_research_findings.md` §4.3? Is `ptformat.cc` decoding it with
   explicit struct parsing, or does it also struggle with it?
4. Does `ptformat` expose enough info (sample-accurate region position,
   length, source file, fade in/out) to populate DAWproject's `Clip`/`Audio`
   elements correctly?
5. Is there a tempo map in this session, and does `ptformat` expose it?
