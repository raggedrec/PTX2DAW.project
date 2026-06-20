# Research findings — Pro Tools .ptx format (as of this session)

This documents everything **confirmed by direct inspection** of the real
session file `test_data/session.ptx`, cross-referenced against the only
public reverse-engineering work that exists for this format:
[zamaudio/ptformat](https://github.com/zamaudio/ptformat) (LGPL-2.1, C++,
used by Ardour/Mixbus to import PT sessions).

There is **no official Avid specification** for this format. Everything
below is reverse-engineered by third parties and may not hold across all
Pro Tools versions.

## 1. Source of truth

- Code: https://github.com/zamaudio/ptformat
  - `ptformat.cc` / `ptformat.h` — the actual parser (not yet pulled into
    this package — sandbox had no network access; **pull this first** on
    the networked machine)
  - `ptftool.cc` — CLI that prints decoded tracks/regions/sources, good
    ground truth to diff against
  - `ptunxor.cc` — dumps the de-obfuscated byte stream for a session
- Wiki (snapshot archived in `research/ptformat_wiki_block_structure.md`):
  https://github.com/zamaudio/ptformat/wiki/Block-structure-in-HexView-(partial-interpretation)
  — community block-format notes, written against an older PT version (7–12
    era). Field offsets confirmed against our test file are noted below;
    treat anything *not* confirmed as a hypothesis, not fact.
- Confirmed constants directly from `ptformat.cc` (via search-indexed
  source, not yet vendored locally):
  ```cpp
  #define BITCODE   "0010111100101011"
  #define ZMARK     '\x5a'
  #define ZERO_TICKS 0xe8d4a51000ULL
  #define MAX_CONTENT_TYPE 0x3000
  #define MAX_CHANNELS_PER_TRACK 8
  ```
  There's also a version-conditional `unxor10()` routine — PT10+ sessions
  go through an additional XOR/de-obfuscation pass that older versions
  don't need. Our test file did **not** need this (see below), which is
  itself a useful data point.

## 2. File header (confirmed against our test file)

```
offset 0x00        : 0x03
offset 0x01-0x10    : ASCII "0010111100101011"   (the BITCODE)
offset 0x11 (17)    : endianness flag, 0 = little-endian, 1 = big-endian
offset 0x12-0x13    : unknown, 2 bytes
offset 0x14 (20)    : start of block-tree scan
```

For `session.ptx`:
- byte 0 = `0x03` ✓
- bytes 1–16 = `0010111100101011` ✓
- byte 17 = `0x00` → little-endian
- **No XOR/decryption layer was needed** — the file is plaintext-readable
  block structure straight away. This matches `ptformat`'s
  version-conditional decryption: some PT version/platform combos store the
  session unobfuscated. (We don't yet know which PT version produced this
  session — that's one of the first things to confirm once `ptftool` is
  built, since `ptftool` prints `ptf.version()`.)

## 3. Block-tree structure (confirmed)

Every block starts with a marker byte `0x5a` ("Z"), followed by:

```
offset +0  (1 byte)  : 0x5a marker
offset +1  (2 bytes) : block_type      (u16, LE if file is LE)
offset +3  (4 bytes) : block_size      (u32) — size of everything AFTER this header
offset +7  (2 bytes) : content_type    (u16) — first 2 bytes of the block's content
offset +9  ...       : block content (block_size - 2 bytes remain after content_type)
```

Total block size on disk = `1 + 2 + 4 + block_size`.

Blocks nest: child blocks are found by scanning for `0x5a` markers strictly
within the parent's content range. This is exactly what
`src/ptblocks.py` implements (`read_block_at`), and it works — see below.

## 4. Confirmed content-type blocks (from our test file)

### 4.1 Session path block — content_type `0x6720`

Found at byte offset 31 in our test file. Layout (confirmed field-by-field
against real bytes):

```
u32        unknown
u32        unknown (often 0x2a000000)
u16        unknown
u64        unknown (looks like a timestamp or GUID fragment)
u32        unknown (often 0x0a000000 / 10)
string     Info1   ("Info #1" placeholder in our file — unused/default)
string     Info2   ("Info #2")
string     Info3   ("Info #3")
string     Info4   ("Info #4")
string     Info5   ("Info #5")
u64 u64 u64        three empty/zero fields
u32        path depth (5 in our file)
path[depth] strings: each is (u32 len, ascii bytes)
string     filename
...        (trailing bytes not yet decoded)
```

`string` here = `u32 length` followed by that many ASCII bytes (no null
terminator).

**Confirmed real output for our test file:**
```
path depth: 5
path parts: ['DRIVE', 'Sessions', 'Artist', 'Album', 'Session']
filename:   'session.ptx'
```
This is the literal volume/folder path to the session file on the original
machine. Exact match — good confirmation the layout above is right, at
least for this PT version.

### 4.2 Track/channel name list — content_type `0x2519`

Found at byte offset 362, block_size 11520, with **20 child blocks** of
content_type `0x251a`, each containing one track/channel's name and what
looks like a GUID/timestamp pair. Confirmed names extracted directly,
matching the real session:

```
FX Folder, Reverb Return, Delay Return, DRUMS, BASS, GTRS, KEYS,
VOCALS A, VOCALS BV, Mix Bus, Click, KICK, SNARE, TOM, PERC, PERC 2,
ACO.dup1, ... (20 total)
```

These line up exactly with the channel/folder structure implied by the
audio filenames in the session's `Audio Files/` folder (e.g. `ACO.dup1.cm.wav`,
drum mic names, etc).

Each `0x251a` child visibly contains a string name and what looks like a
repeated GUID/timestamp (16 bytes, appears twice) plus an incrementing
index, followed by a nested `0x5a` block (content `0x4420`, size 4,
content = small int, meaning unknown). **However: a first-pass attempt at
guessing the exact byte offsets of the leading length-prefixed string field
was WRONG** — it consistently read the string starting 1-2 bytes too late,
producing garbled names like `" Folder"` instead of `"FX Folder"`, `"UMS"`
instead of `"DRUMS"`, etc. The underlying hex+ASCII read was correct and
showed the full names; only the *programmatic field-by-field extraction*
attempt was wrong. (The original raw block dump that demonstrated this was a
verbatim dump of the private test session and has been removed from this repo
for privacy.)

**Do not trust a quick guessed struct layout for this content type.** It
needs to be derived properly from the real `ptformat.cc` source (which
almost certainly has exact struct-parsing code for this content type,
since `ptformat`'s whole job is extracting track names correctly) rather
than re-guessed byte-by-byte. This is a good concrete example of why
"get the real source first" (see `docs/03_next_steps_networked.md`) beats
continued blind reverse-engineering.

The `0x4420` nested block's meaning is **not yet decoded** — hypothesis:
folder/track type flag or parent-folder link. Needs `ptftool` ground truth.

### 4.3 Everything else — NOT YET DECODED

After the `0x2519` block ends (~byte 11889), there is a **~2.08MB span with
no `0x5a` markers at all** before the structure resumes at byte 2,097,162.
This is almost certainly where the heavy data lives:
- Audio file list / source table
- Region definitions (start/length/offset, fades)
- Track→region assignments
- Possibly Melodyne/ARA region data (this session has ARA Data — see below)
- Possibly plugin chunks

We confirmed this is **not zlib-compressed** (checked all `78 01` / `78 9c`
/ `78 da` byte pairs in that range — none are valid zlib stream starts; the
hand­ful that exist are coincidental byte pairs inside binary data, not real
streams). It's likely either:
- A different/raw binary encoding `ptformat.cc` decodes with explicit
  struct logic rather than the generic block-walker, or
- XOR-obfuscated (this is exactly what `unxor10()` might be for — **we have
  not tried XOR-decoding this region** because we don't have the actual key
  schedule, only its name from search results)

**This is the #1 thing to resolve using the real `ptformat.cc` source.**

## 5. Test file inventory (for reference)

`session.ptx` is a real-world session, useful because it's NOT a toy
example:
- 2,588,772 bytes
- Has audio tracks (drums, bass, guitars, keys, vocals x2, percussion)
- Has FX returns (Reverb Return, Delay Return) and a folder track
- Has a click track
- Has **ARA Data / Melodyne** region data alongside it (pitch-correction
  metadata) — this is a good stress test since DawVert-style converters
  typically don't handle ARA at all; scoping ARA out explicitly for v1 is
  reasonable
- Comes with 4 session backups (`Session File Backups/session.bak.NNN.ptx`)
  — useful for diffing two saves of the same session to isolate which bytes
  change between edits (a good reverse-engineering technique we have not
  used yet — diff `.ptx` against `.bak.000.ptx`)
- Has a `WaveCache.wfm` file — separate from the `.ptx`, likely waveform
  overview/peak cache, not session data; probably out of scope

## 6. Tooling status — RESOLVED

The opaque ~2MB region (§4.3) is fully decoded by `zamaudio/ptformat`'s
explicit struct parser (not a generic block walk). We vendored ptformat into
`src/ptformat_vendor/` and built `src/ptdump_json`, which dumps the parsed
session (66 wavs, 399 regions, 408 track placements, plus MIDI) as JSON. Its
output was diffed **placement-for-placement** against `ptftool`'s own dump:
all 408 audio track placements match exactly (name, track index, region index,
absolute start). `src/ptblocks.py` is retained only as the original
exploratory block-walker.

Two implementation details that bit us and are worth recording:

- **Rate factor.** `libptformat` scales every position/length by
  `_ratefactor = targetrate / sessionrate`, set from the `targetsr` argument to
  `load()`. Passing a bogus/`-1` target rate silently corrupts all positions.
  `ptdump_json` does a two-pass load (read `sessionrate()`, then reload with
  `targetsr == sessionrate`) so positions come out in **native samples**,
  rate-independent.

## 7. Ticks-timebase tracks — the one real ptformat gap we hit (and fixed)

Pro Tools tracks have a **timebase: Samples or Ticks**. In `session.ptx`,
44 of 55 tracks are sample-based (libptformat decodes their region positions
correctly) but **11 are tick-based**, and libptformat mis-reads those: its
audio placement path (`ptformat.cc`, content type `0x1054`/`0x104f`) reads only
the low 4 bytes of the position field and never subtracts `ZERO_TICKS`, so it
reports absolute positions in the billions of samples (e.g. `3579107328`,
~20 hours). The MIDI path *does* subtract `ZERO_TICKS` (and reads 5 bytes), but
the audio path doesn't.

The position field on these tracks is `ZERO_TICKS + ticks`, where
`ZERO_TICKS = 0xE8D4A51000` and there are `960000` ticks per quarter note.
Reconstruction that's independent of the (unread) high byte, valid for any
session shorter than ~24 days:

```
ticks  = (raw_startpos - (ZERO_TICKS mod 2^32)) mod 2^32
beats  = ticks / 960000            # quarter notes
seconds = beats * 60 / tempo
```

Verified against the test file: all 11 tick-based tracks then land on a clean
musical grid within the session (6 s – 283 s, vs the session's ~292 s of
audio), versus the 80 000+ second garbage libptformat reports. Detection is
unambiguous because the two encodings are cleanly separated by magnitude:
sample-based raw positions max out at ~13.5M here, tick-based raw positions
start at ~3.575e9. `src/ptx2dawproject.py` treats any `startpos > 2^31`
(~12.4 h of samples — impossible for real audio) as tick-encoded and converts
it. Because the conversion is tempo-dependent and ptformat exposes no tempo
map, pass `--tempo` (the session name usually states it; we default to 120 BPM
with a warning otherwise).

## 8. Known v1 limitations (inherited, documented, out of scope)

- **Folder/group tracks**: libptformat does not expose the PT10–12 group
  hierarchy, so the DRUMS/BASS/GTRS/KEYS/etc. *folder* tracks seen in §4.2
  are absent; only the leaf audio tracks are exported. This is a documented
  ptformat limitation, not a bug here.
- **Stereo tracks** are exported as two mono tracks (e.g. `Audio 1` appears
  twice, L and R) because ptformat models one track per channel.
- **No tempo map / MIDI / automation / plugins / fades / ARA** — see
  `02_architecture_and_scope.md`. Tempo is flat and user-supplied.
