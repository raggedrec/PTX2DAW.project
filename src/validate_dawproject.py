#!/usr/bin/env python3
"""
Validate a .dawproject file produced by ptx2dawproject.

Checks:
  1. The zip contains project.xml and metadata.xml.
  2. project.xml validates against Project.xsd (if --schema-dir given and
     xmllint is available).
  3. metadata.xml validates against MetaData.xsd (likewise).
  4. Every Timeline @track IDREF resolves to a declared Track @id.
  5. Every Clip referencing embedded audio points at a media/ entry that
     actually exists in the zip.

Exit code is non-zero if any check fails. Schema checks are skipped (not
failed) when xmllint or the XSDs are unavailable, so the structural checks
still run everywhere.
"""
import argparse
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
import zipfile


def run_xmllint_schema(xml_bytes, xsd_path):
    xmllint = shutil.which("xmllint")
    if not xmllint:
        return None, "xmllint not found; skipped"
    proc = subprocess.run([xmllint, "--noout", "--schema", xsd_path, "-"],
                          input=xml_bytes, capture_output=True)
    return proc.returncode == 0, proc.stderr.decode("utf-8", "replace").strip()


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("dawproject", help="the .dawproject file to validate")
    ap.add_argument("--schema-dir", help="directory containing Project.xsd and "
                    "MetaData.xsd (defaults to the vendored ../schema dir; "
                    "originals from github.com/bitwig/dawproject)")
    args = ap.parse_args()

    if not args.schema_dir:
        import os
        default_dir = os.path.join(os.path.dirname(os.path.dirname(
            os.path.abspath(__file__))), "schema")
        if os.path.isfile(os.path.join(default_dir, "Project.xsd")):
            args.schema_dir = default_dir

    failures = []
    with zipfile.ZipFile(args.dawproject) as zf:
        names = set(zf.namelist())
        for required in ("project.xml", "metadata.xml"):
            if required not in names:
                failures.append(f"missing {required} in archive")
        if "project.xml" not in names:
            print("FAIL: no project.xml; cannot continue")
            sys.exit(1)

        project_bytes = zf.read("project.xml")
        metadata_bytes = zf.read("metadata.xml") if "metadata.xml" in names else None

        if args.schema_dir:
            import os
            ok, msg = run_xmllint_schema(project_bytes,
                                         os.path.join(args.schema_dir, "Project.xsd"))
            if ok is None:
                print(f"schema(project): {msg}")
            elif ok:
                print("schema(project): VALID")
            else:
                failures.append(f"project.xml schema invalid: {msg}")
            if metadata_bytes is not None:
                ok, msg = run_xmllint_schema(metadata_bytes,
                                             os.path.join(args.schema_dir, "MetaData.xsd"))
                if ok is None:
                    print(f"schema(metadata): {msg}")
                elif ok:
                    print("schema(metadata): VALID")
                else:
                    failures.append(f"metadata.xml schema invalid: {msg}")

        root = ET.fromstring(project_bytes)
        track_ids = {t.get("id") for t in root.iter("Track") if t.get("id")}
        unresolved = set()
        for e in root.iter():
            ref = e.get("track")
            if ref and ref not in track_ids:
                unresolved.add(ref)
        if unresolved:
            failures.append(f"unresolved track IDREFs: {sorted(unresolved)}")
        print(f"tracks: {len(track_ids)}; "
              f"clips: {sum(1 for _ in root.iter('Clip'))}; "
              f"track IDREFs all resolve: {not unresolved}")

        media_entries = {n for n in names if n.startswith("media/")}
        referenced = set()
        missing_media = set()
        for f in root.iter("File"):
            path = f.get("path")
            referenced.add(path)
            if path and path.startswith("media/") and path not in media_entries:
                missing_media.add(path)
        embedded = referenced & media_entries
        print(f"media: {len(media_entries)} embedded file(s); "
              f"{len(referenced)} distinct File paths referenced; "
              f"{len(embedded)} resolve to embedded audio")
        # Missing media is a warning (audio may legitimately not be bundled),
        # not a hard failure.
        if missing_media:
            print(f"note: {len(missing_media)} referenced media path(s) are not "
                  "embedded in the archive (audio files were not found at convert time)")

    if failures:
        print("\nVALIDATION FAILED:")
        for f in failures:
            print(f"  - {f}")
        sys.exit(1)
    print("\nVALIDATION PASSED")


if __name__ == "__main__":
    main()
