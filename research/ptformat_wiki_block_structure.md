# Archived: zamaudio/ptformat wiki — "Block structure in HexView (partial interpretation)"

Source: https://github.com/zamaudio/ptformat/wiki/Block-structure-in-HexView-(partial-interpretation)
Author: Maurits Lamers, edited Jan 14, 2019 (1 revision)

This is an archived copy fetched during a research session (no network
access to re-fetch later), included here so the next person doesn't have
to re-find it. It is the single most useful piece of public documentation
on the `.ptx`/`.ptf` block format. It predates current `ptformat.cc` by
several years — treat version-specific details (esp. content type meanings)
as a starting hypothesis to verify against the real current source, not
ground truth.

NOTE: this page describes a standalone Node.js script
(`read_unxored_ptformat.js`) that takes an **already de-obfuscated** PT
session (i.e. you must run it through something like `ptunxor` first) and
prints a structured hex/field view.

---

## Confirmed constants

```js
// header check
file[0] === 0x03 && file.toString('ascii',1,17) === "0010111100101011"
const isBigEndian = !!file[17]; // 0 if LE, 1 if BE
```

Scanning for blocks starts around byte offset 20 (bytes 18–19 are of
unknown meaning).

## Block format

```js
function readBlockAt (buffer, pos, parentBlock) {
  if (buffer[pos] !== 0x5a) { /* not a block start */ }
  const blockType    = readUInt16(pos + 1);   // LE or BE per isBigEndian
  const blockSize     = readUInt32(pos + 3);
  const contentType   = readUInt16(pos + 7);
  const totalBlockSize = 1 + 2 + 4 + blockSize;
  const blockContent  = buffer.slice(pos + 7, pos + totalBlockSize);
  // recursively find child 0x5a markers within [pos+7, pos+totalBlockSize)
}
```

(Note: this matches exactly what `src/ptblocks.py` in this package
implements, and it has been confirmed working against our real test file.)

## Known content types (LE byte-pair notation, as the author found easiest
to spot in a hex viewer — i.e. "0x6720" means bytes `67 20` in the file)

| Content type | Meaning |
|---|---|
| `0x0300` | product info, including version (Product name, Major/Minor/Patch version, Version text, Release, File type name, Operating System) |
| `0x0410` | audio content list, always block type 2. Has child `0x3a10` containing the actual file list. |
| `0x0310` | audio file metadata (file number) |
| `0x0110` | metadata block: sample rate, bitness, number of samples/frames |
| `0x3a10` | audio file list (paths + filenames), marked with 0x01 (directory) / 0x02 (file) type bytes |
| `0x1a27` | only in PT12+, contains "Markers" |
| `0x2810` | session settings: bitness, sample rate, path to I/O settings file |
| `0x6720` | session info / path of session — CONFIRMED against our real file, see below |
| `0x1125` | "Snaps" block |
| `0x1925` | unlabeled in the wiki, but appears to relate to track/channel definitions — in OUR test file, the analogous content type `0x2519` (note: byte order can differ in display vs file) held all 20 track/channel names. Likely the same family. |

## `0x6720` layout (CONFIRMED field-accurate against our test file `session.ptx`)

```js
{
  unknown32, unknown32 /* 0x2a000000 */, unknown16, unknown64,
  unknown32 /* 0x0a000000 */,
  Info1, Info2, Info3, Info4, Info5,   // strings
  unknown64 (empty) x3,
  pathToFilename,                       // 'path' type: u32 depth + depth*(u32 len + str)
  filename,                             // string
  unknown32
}
```
Our test file decoded this exactly to:
```
Info1..5: "Info #1".."Info #5"   (placeholder/unused values)
path: DRIVE / Sessions / Artist / Album / Session
filename: session.ptx
```

## `0x0410` audio file list parser (from the wiki's JS, paraphrased)

The block has a child with content type `0x3a10` holding a list where each
entry is either:
- `0x01` = directory marker, followed by a counter and a (u32 len + str)
  path component (consecutive `0x01` entries concatenate into nested
  directory paths)
- `0x02` = file marker, followed by a u32 "file type" (looks like it
  encodes the 4-char codec tag, e.g. `WAVE`/`AIFF` read as an int) and a
  (u32 len + str) filename

This was NOT yet confirmed against our test file — the `0x0410`/`0x3a10`
content types were not found in our test file's parsed block tree, which
suggests either (a) this PT version encodes the audio file list
differently, or (b) it lives inside the unexplained ~2MB opaque region we
found (see `01_research_findings.md` §4.3) which our block-walker doesn't
yet successfully descend into.

## Other partially-decoded notes from the wiki (UNCONFIRMED, included for reference)

```
Regions per track:
  block type 0x02 00
  content type 0x5210
  uint32 string length
  char[] (track name?)
  uint32 regions per track

  block 0x5a
  block type 1
  content type 0x5010
    nested block 0x5a
    block type 7
    content type 0x4f10
    uint16 number
    uint32 tr.reg.index
    uint32 tr.reg.offset
```

```
Sample offset block:
  content type 0x0b10 LE
  uint32 possible number of blocks to follow
  nested block 0x5a, block type 0x0600, content type 0x0810
    nested block 0x5a, block type 0x0c00, content type 0x0710
    uint32 string length, char[] name
    uint16 (empty?)
    uint16 (0x1000 or 0x2000)
    uint8 (usually zero)
    uint16 length
```

These are exactly the structures needed for region/track-region mapping —
high priority to confirm once the real `ptformat.cc` source is available,
since that's the part of the format this project actually needs most.

## Full original script

The complete Node.js script is preserved in
`research/read_unxored_ptformat.js` in this package for direct reuse (just
needs Node.js, no other deps). Run it as:

```
./ptunxor "session.ptx" > session.unxor
node read_unxored_ptformat.js session.unxor
```
