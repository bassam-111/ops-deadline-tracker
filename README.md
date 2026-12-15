# Ops Deadline Tracker

[![CI](https://github.com/bassam-111/ops-deadline-tracker/actions/workflows/ci.yml/badge.svg)](https://github.com/bassam-111/ops-deadline-tracker/actions/workflows/ci.yml)

A small operations tool for people who juggle many client tasks at once:
it reads tasks from a CSV, flags what is overdue / due today / due soon,
and drafts a polite follow-up message for anything that needs chasing.

This is the kind of tool an Operations Executive actually uses every day:
less time checking spreadsheets, fewer missed deadlines, faster follow-ups.

## Run the CLI

Start with the demo — it generates sample tasks dated relative to today,
so you always see a realistic mix of overdue, due today, due soon,
on track, and completed:

```bash
python tracker.py --demo
```

For your own task list:

```bash
python tracker.py tasks.csv
```

The bundled `tasks.csv` has fixed Dec 2026 sample dates (a mix of
overdue / due soon / on track / completed as of 2026-12-12), so run
against a much later date every open row simply reads as overdue. Use
`--today` to view any CSV as of a specific date (for example, to
reproduce the sample mix), or `--demo` for dates relative to today:

```bash
python tracker.py tasks.csv --today 2026-12-12
python tracker.py --demo
```

Malformed rows (missing columns, unparseable `due_date`) are reported
with the row number instead of a traceback.

## Run the web UI

```bash
pip install -r requirements.txt
python app.py
```

Then open http://127.0.0.1:5000 (add `?today=2026-12-12` to reproduce
the bundled sample mix on a later date).

## Task file format

`tasks.csv` columns: `id, client, task, owner, due_date (YYYY-MM-DD), status (open/done)`

## Status rules

- `overdue` — due date is before today
- `due_today` — due today
- `due_soon` — due within the next 3 days
- `on_track` — due later
- `completed` — status is `done`

## Built with

Python (standard library for the core logic) + Flask for the UI. No database
needed — swap `tasks.csv` for your own task list and it just works.

## Tests

```bash
python -m pytest -q
```

GitHub Actions runs the test suite and a CLI smoke test on Python
3.10–3.13 for every push to `main` and every pull request
(see `.github/workflows/ci.yml`).

## License

MIT — see [LICENSE](LICENSE).
