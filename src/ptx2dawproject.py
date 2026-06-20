#!/usr/bin/env python3
"""
ptx2dawproject - convert an Avid Pro Tools session (.ptx) to a DAWproject
(.dawproject) file.

Pipeline:
    .ptx  --[ptdump_json, linked against vendored zamaudio/ptformat]-->  JSON
          --[this script]-->  .dawproject (zip of project.xml + metadata.xml
                                            + media/*.wav)

Scope (v1): audio tracks, regions/clips, and their source audio only.
Out of scope: MIDI, automation, plugin state, fades, tempo maps, ARA/Melodyne
data, folder/group hierarchy (ptformat itself doesn't expose PT10-12 groups).
"""
import argparse
import json
import os
import shutil
import struct
import subprocess
import sys
import wave
import xml.etree.ElementTree as ET
import zipfile


# --- Pro Tools "ticks timebase" handling --------------------------------
#
# Pro Tools tracks have a timebase: Samples or Ticks. Sample-based tracks
# store region placements directly as sample positions, which libptformat
# decodes correctly. Tick-based tracks store positions as a 5-byte value of
# the form (ZERO_TICKS + ticks); libptformat's audio path only reads the low
# 4 bytes and never subtracts ZERO_TICKS, so it reports a garbage position in
# the billions. We detect those here and reconstruct the real tick position.
#
# Reconstruction (high-byte independent, valid for any session shorter than
# ~24 days): ticks = (raw - (ZERO_TICKS mod 2^32)) mod 2^32.
# Then beats(quarters) = ticks / TICKS_PER_QUARTER, and seconds depends on
# tempo. See docs/01_research_findings.md for the derivation.
ZERO_TICKS = 0xE8D4A51000
ZERO_TICKS_LOW32 = ZERO_TICKS & 0xFFFFFFFF
TICKS_PER_QUARTER = 960000
# A sample position above this is physically implausible (~12.4 h @ 48 kHz)
# and therefore a mis-read tick-based value, not a real sample count.
SAMPLE_POS_LIMIT = 1 << 31


def is_tick_encoded(raw_startpos):
    return raw_startpos > SAMPLE_POS_LIMIT


def reconstruct_ticks(raw_startpos):
    return (raw_startpos - ZERO_TICKS_LOW32) % (1 << 32)


def startpos_seconds(raw_startpos, sessionrate, tempo):
    """Return (seconds, was_tick_encoded) for a track placement's start."""
    if is_tick_encoded(raw_startpos):
        quarters = reconstruct_ticks(raw_startpos) / float(TICKS_PER_QUARTER)
        return quarters * (60.0 / tempo), True
    return raw_startpos / float(sessionrate), False


def find_ptdump_json_bin():
    here = os.path.dirname(os.path.abspath(__file__))
    candidate = os.path.join(here, "ptdump_json")
    if os.path.isfile(candidate) and os.access(candidate, os.X_OK):
        return candidate
    found = shutil.which("ptdump_json")
    if found:
        return found
    return None


def run_ptdump(ptx_path, ptdump_bin):
    out = subprocess.run([ptdump_bin, ptx_path], capture_output=True, check=False)
    if out.returncode != 0:
        sys.stderr.write(out.stderr.decode("utf-8", "replace"))
        raise RuntimeError(f"ptdump_json failed on {ptx_path!r} (exit {out.returncode})")
    return json.loads(out.stdout.decode("utf-8"))


def find_audio_file(filename, search_dirs):
    for d in search_dirs:
        candidate = os.path.join(d, filename)
        if os.path.isfile(candidate):
            return candidate
    return None


def default_search_dirs(ptx_path):
    """Standard Pro Tools session layout: <SessionFolder>/Audio Files/,
    plus a couple of shallow fallbacks for sessions that got reorganized."""
    session_dir = os.path.dirname(os.path.abspath(ptx_path))
    dirs = [
        os.path.join(session_dir, "Audio Files"),
        session_dir,
    ]
    # one level up, in case the .ptx was copied out of its session folder
    parent = os.path.dirname(session_dir)
    dirs.append(os.path.join(parent, "Audio Files"))
    return [d for d in dirs if os.path.isdir(d)]


def probe_wav(path):
    """Return (channels, samplerate, duration_seconds) by reading the real
    file header, or None if it can't be read as a WAV."""
    try:
        with wave.open(path, "rb") as wf:
            channels = wf.getnchannels()
            rate = wf.getframerate()
            nframes = wf.getnframes()
            return channels, rate, (nframes / float(rate) if rate else 0.0)
    except (wave.Error, EOFError, struct.error, OSError):
        return None


def el(parent, tag, attrib=None, text=None):
    attrib = {k: v for k, v in (attrib or {}).items() if v is not None}
    e = ET.SubElement(parent, tag, attrib) if parent is not None else ET.Element(tag, attrib)
    if text is not None:
        e.text = text
    return e


def fmt(x):
    """Format a float for XML output without trailing noise."""
    return repr(round(float(x), 9))


def build_project(data, tempo, media_plan):
    """media_plan: dict wav_index -> dict(zip_path, channels, samplerate, duration)"""
    sessionrate = float(data["sessionrate"])

    project = ET.Element("Project", {"version": "1.0"})
    el(project, "Application", {"name": "ptx2dawproject", "version": "0.1"})

    if tempo is not None:
        transport = el(project, "Transport")
        el(transport, "Tempo", {"value": fmt(tempo), "unit": "bpm"})

    structure = el(project, "Structure")

    # group flat track/region placements by track_index, preserving first-seen order
    tracks_by_index = {}
    order = []
    for t in data["tracks"]:
        idx = t["track_index"]
        if idx not in tracks_by_index:
            tracks_by_index[idx] = {"name": t["track_name"], "clips": []}
            order.append(idx)
        tracks_by_index[idx]["clips"].append(t)

    track_ids = {idx: f"track_{idx}" for idx in order}
    for idx in order:
        el(structure, "Track", {
            "id": track_ids[idx],
            "name": tracks_by_index[idx]["name"],
            "contentType": "audio",
            "loaded": "true",
        })

    arrangement = el(project, "Arrangement")
    top_lanes = el(arrangement, "Lanes")

    for idx in order:
        trk = tracks_by_index[idx]
        track_lanes = el(top_lanes, "Lanes", {
            "track": track_ids[idx],
            "timeUnit": "seconds",
        })
        clips_el = el(track_lanes, "Clips")
        for c in trk["clips"]:
            startpos, _ = startpos_seconds(c["startpos"], sessionrate, tempo)
            # region length/offset are always sample-based source properties;
            # clamp the occasional negative value libptformat reports.
            length_s = max(c["length"], 0) / sessionrate
            offset_s = max(c["sampleoffset"], 0) / sessionrate
            startpos = max(startpos, 0.0)

            clip = el(clips_el, "Clip", {
                "time": fmt(startpos),
                "duration": fmt(length_s),
                "contentTimeUnit": "seconds",
                "playStart": fmt(offset_s),
                "playStop": fmt(offset_s + length_s),
                "name": c["region_name"],
            })

            wav_idx = c["wav_index"]
            media = media_plan.get(wav_idx)
            if media:
                audio = el(clip, "Audio", {
                    "channels": str(media["channels"]),
                    "sampleRate": str(media["samplerate"]),
                    "duration": fmt(media["duration"]),
                })
                el(audio, "File", {"path": media["zip_path"], "external": "false"})
            else:
                # source audio not found on disk; emit a structurally valid
                # placeholder so the clip/timeline layout is still complete
                audio = el(clip, "Audio", {
                    "channels": "1",
                    "sampleRate": str(int(sessionrate)),
                    "duration": fmt(length_s + offset_s),
                })
                el(audio, "File", {"path": f"media/{c['wav_filename']}", "external": "false"})

    return project


def indent(elem, level=0):
    pad = "  "
    i = "\n" + level * pad
    children = list(elem)
    if children:
        if not elem.text or not elem.text.strip():
            elem.text = i + pad
        for child in children[:-1]:
            indent(child, level + 1)
            if not child.tail or not child.tail.strip():
                child.tail = i + pad
        indent(children[-1], level + 1)
        if not children[-1].tail or not children[-1].tail.strip():
            children[-1].tail = i
    if level and (not elem.tail or not elem.tail.strip()):
        elem.tail = i


def to_xml_bytes(elem):
    indent(elem)
    return b'<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(elem, encoding="utf-8")


def build_metadata(title):
    meta = ET.Element("MetaData")
    el(meta, "Title", text=title)
    return meta


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("ptx", help="input .ptx session file")
    ap.add_argument("out", help="output .dawproject file")
    ap.add_argument("--ptdump-json-bin", help="path to the ptdump_json binary "
                     "(default: look next to this script, then $PATH)")
    ap.add_argument("--json", help="use a pre-generated ptdump_json JSON file "
                     "instead of invoking the binary")
    ap.add_argument("--audio-dir", action="append", default=[],
                     help="extra directory to search for referenced .wav files "
                     "(can be given multiple times); searched before the default "
                     "'<session folder>/Audio Files'")
    ap.add_argument("--tempo", type=float, default=None,
                     help="flat tempo (BPM) to embed; ptformat exposes no tempo "
                     "map, so this is a manual override. Omit to skip Transport/Tempo.")
    ap.add_argument("--no-media", action="store_true",
                     help="skip locating/copying audio; emit clip/track structure only")
    args = ap.parse_args()

    if args.json:
        with open(args.json, "r", encoding="utf-8") as f:
            data = json.load(f)
    else:
        ptdump_bin = args.ptdump_json_bin or find_ptdump_json_bin()
        if not ptdump_bin:
            sys.exit("error: ptdump_json binary not found. Build it with "
                      "`make -C src` or pass --ptdump-json-bin / --json.")
        data = run_ptdump(args.ptx, ptdump_bin)

    print(f"PT version {data['version']}, session rate {data['sessionrate']} Hz")
    print(f"{len(data['audiofiles'])} wavs, {len(data['regions'])} regions, "
          f"{len(data['tracks'])} placed clips")

    media_plan = {}
    missing = []
    if not args.no_media:
        search_dirs = list(args.audio_dir) + default_search_dirs(args.ptx)
        for w in data["audiofiles"]:
            path = find_audio_file(w["filename"], search_dirs)
            if not path:
                missing.append(w["filename"])
                continue
            probed = probe_wav(path)
            if probed:
                channels, samplerate, duration = probed
            else:
                channels, samplerate = 1, int(data["sessionrate"])
                duration = w["length"] / float(data["sessionrate"])
            media_plan[w["index"]] = {
                "src_path": path,
                "zip_path": f"media/{w['filename']}",
                "channels": channels,
                "samplerate": samplerate,
                "duration": duration,
            }

    if missing:
        print(f"warning: {len(missing)}/{len(data['audiofiles'])} referenced audio "
              f"files not found (searched {search_dirs if not args.no_media else []}); "
              "clips for these will reference media/<filename> without embedded audio")
        for m in missing[:10]:
            print(f"  missing: {m}")
        if len(missing) > 10:
            print(f"  ... and {len(missing) - 10} more")

    # Tick-based tracks need a tempo to place correctly (ptformat exposes no
    # tempo map). Default to 120 BPM with a loud warning if the user didn't
    # supply one and such tracks exist.
    n_tick = sum(1 for t in data["tracks"] if is_tick_encoded(t["startpos"]))
    tempo = args.tempo
    if n_tick:
        tick_tracks = len({t["track_index"] for t in data["tracks"]
                           if is_tick_encoded(t["startpos"])})
        if tempo is None:
            tempo = 120.0
            print(f"warning: {tick_tracks} track(s) ({n_tick} clips) use a "
                  "Pro Tools 'ticks' timebase; their positions depend on tempo, "
                  "but none was given. Assuming 120 BPM — pass --tempo for "
                  "correct placement (the session name often states it).")
        else:
            print(f"note: {tick_tracks} track(s) ({n_tick} clips) use a 'ticks' "
                  f"timebase; placing them at {tempo} BPM.")

    project = build_project(data, tempo, media_plan)
    metadata = build_metadata(os.path.splitext(os.path.basename(args.ptx))[0])

    project_xml = to_xml_bytes(project)
    metadata_xml = to_xml_bytes(metadata)

    with zipfile.ZipFile(args.out, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("project.xml", project_xml)
        zf.writestr("metadata.xml", metadata_xml)
        for media in media_plan.values():
            zf.write(media["src_path"], media["zip_path"])

    n_tracks = len({t["track_index"] for t in data["tracks"]})
    print(f"wrote {args.out}: {n_tracks} tracks, {len(data['tracks'])} clips, "
          f"{len(media_plan)}/{len(data['audiofiles'])} audio files embedded")


if __name__ == "__main__":
    main()
