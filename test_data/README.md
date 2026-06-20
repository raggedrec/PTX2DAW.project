# test_data/

This folder is intentionally empty of session files.

The reverse-engineering and validation work was done against a real Pro Tools
12 session (referenced throughout `docs/` as `session.ptx`), but that is a
personal music project and is **not distributed** with this repository.

To try the converter, drop your own `.ptx` here (or anywhere) and run:

```bash
make build
python3 src/ptx2dawproject.py "test_data/Your Session.ptx" out.dawproject --tempo 120
python3 src/validate_dawproject.py out.dawproject
```

The automated test suite does **not** need a `.ptx` — it runs against a small
synthetic fixture in `tests/fixture_session.json` (the JSON format that
`ptdump_json` emits). Run it with `make test`.
