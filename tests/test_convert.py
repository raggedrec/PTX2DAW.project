#!/usr/bin/env python3
"""
End-to-end test for the pt2dawproject converter.

Runs the converter on tests/fixture_session.json (a synthetic ptdump_json
dump, so no real .ptx is needed), then asserts:
  - the right number of tracks and clips come out;
  - the ticks-timebase track is reconstructed to the correct musical position;
  - a sample-based clip lands at the expected second;
  - negative length / offset values are clamped (never emitted negative);
  - the result passes validate_dawproject.py (schema check included when
    xmllint is available).

Exit code 0 on success, non-zero on any failure. No third-party deps.
"""
import os
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SRC = os.path.join(ROOT, "src")
FIXTURE = os.path.join(HERE, "fixture_session.json")
TEMPO = 120.0


def fail(msg):
    print(f"FAIL: {msg}")
    sys.exit(1)


def approx(a, b, tol=1e-6):
    return abs(a - b) <= tol


def main():
    tmpdir = tempfile.mkdtemp(prefix="pt2daw_test_")
    out = os.path.join(tmpdir, "fixture.dawproject")

    # 1. convert (no media: the fixture's wavs don't exist on disk)
    proc = subprocess.run(
        [sys.executable, os.path.join(SRC, "ptx2dawproject.py"),
         "/synthetic/Test Session/Test Session.ptx", out,
         "--json", FIXTURE, "--tempo", str(TEMPO), "--no-media"],
        capture_output=True, text=True)
    print(proc.stdout.strip())
    if proc.returncode != 0:
        print(proc.stderr)
        fail("converter exited non-zero")
    if not os.path.isfile(out):
        fail("no output file produced")

    # 2. parse the project
    with zipfile.ZipFile(out) as zf:
        names = set(zf.namelist())
        for required in ("project.xml", "metadata.xml"):
            if required not in names:
                fail(f"{required} missing from archive")
        root = ET.fromstring(zf.read("project.xml"))

    tracks = list(root.iter("Track"))
    clips = list(root.iter("Clip"))
    if len(tracks) != 3:
        fail(f"expected 3 tracks, got {len(tracks)}")
    if len(clips) != 4:
        fail(f"expected 4 clips, got {len(clips)}")

    by_name = {c.get("name"): c for c in clips}

    # 3. sample-based clip: startpos 96000 samples / 48000 = 2.0 s
    kick = by_name.get("Kick-01")
    if kick is None or not approx(float(kick.get("time")), 2.0):
        fail(f"Kick-01 time wrong: {kick.get('time') if kick else None} (want 2.0)")

    # 4. ticks-timebase clip: raw 3571427328 -> 3840000 ticks -> 4 quarters
    #    -> at 120 BPM, 4 beats = 2.0 s. The whole point of the ticks fix.
    vocal = by_name.get("Lead Vocal-01")
    if vocal is None or not approx(float(vocal.get("time")), 2.0):
        fail(f"ticks-timebase clip time wrong: "
             f"{vocal.get('time') if vocal else None} (want 2.0)")

    # 5. no negative time / duration / playStart anywhere (edge case clamped)
    for c in clips:
        for attr in ("time", "duration", "playStart", "playStop"):
            v = c.get(attr)
            if v is not None and float(v) < 0:
                fail(f"clip {c.get('name')!r} has negative {attr}={v}")

    # 6. structural + schema validation via the project's own validator
    proc = subprocess.run(
        [sys.executable, os.path.join(SRC, "validate_dawproject.py"), out],
        capture_output=True, text=True)
    print(proc.stdout.strip())
    if proc.returncode != 0:
        print(proc.stderr)
        fail("validate_dawproject.py reported failure")

    print("\nALL TESTS PASSED")


if __name__ == "__main__":
    main()
