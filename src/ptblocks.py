#!/usr/bin/env python3
"""
Block-level walker for Avid Pro Tools .ptx/.ptf session files.

Ported from the community reverse-engineering notes in the zamaudio/ptformat
wiki ("Block structure in HexView") and ptformat.cc constants (BITCODE,
ZMARK = 0x5a). This is a read-only inspection tool, not a full parser --
the goal is to validate block-walking against a real session file and dump
human-readable structure so we can map fields with confidence before writing
the C++ DAWproject exporter.
"""
import struct
import sys
import zlib

ZMARK = 0x5A
BITCODE = b"0010111100101011"


class Block:
    __slots__ = ("pos", "block_type", "block_size", "content_type",
                 "total_size", "content", "children", "parent")

    def __init__(self, pos, block_type, block_size, content_type, content, parent):
        self.pos = pos
        self.block_type = block_type
        self.block_size = block_size
        self.content_type = content_type
        self.content = content
        self.children = []
        self.parent = parent
        self.total_size = 1 + 2 + 4 + block_size


def read_block_at(buf, pos, parent=None):
    if buf[pos] != ZMARK:
        return None, pos + 1
    if pos + 7 > len(buf):
        return None, pos + 1
    block_type = struct.unpack_from("<H", buf, pos + 1)[0]
    block_size = struct.unpack_from("<I", buf, pos + 3)[0]
    if pos + 7 > len(buf):
        return None, pos + 1
    content_type = struct.unpack_from("<H", buf, pos + 7)[0]
    total_size = 1 + 2 + 4 + block_size
    end = pos + total_size
    if end > len(buf) or block_size < 2:
        return None, pos + 1
    content = buf[pos + 7: end]
    blk = Block(pos, block_type, block_size, content_type, content, parent)

    # recurse: find child 0x5a markers strictly inside this block's content
    content_start = pos + 1 + 2 + 4
    search_from = content_start
    while True:
        child_pos = buf.find(bytes([ZMARK]), search_from, end)
        if child_pos == -1:
            break
        child, _ = read_block_at(buf, child_pos, blk)
        if child:
            blk.children.append(child)
            search_from = child_pos + child.total_size
        else:
            search_from = child_pos + 1
    return blk, end


def walk_top_level(buf, start):
    blocks = []
    i = start
    n = len(buf)
    while i < n:
        if buf[i] == ZMARK:
            blk, end = read_block_at(buf, i)
            if blk:
                blocks.append(blk)
                i = end
                continue
        i += 1
    return blocks


def count_blocks(blocks):
    total = 0
    for b in blocks:
        total += 1 + count_blocks(b.children)
    return total


def printable(b):
    return "".join(chr(c) if 32 <= c < 127 else "." for c in b)


def hexdump_short(content, maxlen=64):
    c = content[:maxlen]
    hexs = " ".join(f"{x:02x}" for x in c)
    return hexs, printable(c)


def describe(blk, indent=0, max_depth=6, content_filter=None):
    pad = "  " * indent
    lines = []
    if content_filter is None or blk.content_type in content_filter:
        hx, pr = hexdump_short(blk.content)
        lines.append(f"{pad}type=0x{blk.block_type:04x} size={blk.block_size} "
                     f"content=0x{blk.content_type:04x} pos={blk.pos} nchild={len(blk.children)}")
        lines.append(f"{pad}  {hx}")
        lines.append(f"{pad}  {pr}")
    if indent < max_depth:
        for c in blk.children:
            lines.extend(describe(c, indent + 1, max_depth, content_filter))
    return lines


def main():
    path = sys.argv[1] if len(sys.argv) > 1 else None
    if not path:
        print("usage: ptblocks.py <file.ptx>")
        sys.exit(1)
    data = open(path, "rb").read()
    if data[0] != 0x03 or data[1:17] != BITCODE:
        print("WARNING: header bitcode not matched, trying anyway")
    is_be = data[17] if len(data) > 17 else 0
    print(f"file size: {len(data)}")
    print(f"bitcode: {data[1:17]}")
    print(f"is_bigendian byte: {is_be}")

    start = 20  # per community notes: scan starts around offset 20
    blocks = walk_top_level(data, start)
    total = count_blocks(blocks)
    print(f"top-level blocks: {len(blocks)}")
    print(f"total blocks (incl nested): {total}")
    print()

    # Print top-level block type/content-type histogram
    from collections import Counter
    hist = Counter()

    def walk_all(bs):
        for b in bs:
            hist[(b.block_type, b.content_type)] += 1
            walk_all(b.children)

    walk_all(blocks)
    print("block_type/content_type histogram (top 40):")
    for (bt, ct), cnt in hist.most_common(40):
        print(f"  type=0x{bt:04x} content=0x{ct:04x} count={cnt}")
    print()

    # dump top-level blocks briefly
    print("=== Top-level blocks (depth<=2) ===")
    for b in blocks[:60]:
        for line in describe(b, 0, max_depth=2):
            print(line)
        print()


if __name__ == "__main__":
    main()
