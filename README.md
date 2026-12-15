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

Malformed rows are reported with the row number instead of a traceback:
missing columns, too many fields (quote values that contain commas),
an unparseable `due_date`, a status other than `open`/`done`, an unknown
priority, or a duplicate `id`.

### Filter, sort and export

```bash
python tracker.py tasks.csv --owner Bassam --status overdue,due_soon
python tracker.py tasks.csv --client "Acme Media" --sort priority
python tracker.py tasks.csv --soon-days 7 --group-by owner
python tracker.py tasks.csv --format json            # also: csv, markdown, ics
python tracker.py tasks.csv --format ics --output deadlines.ics
```

| Option | What it does |
|---|---|
| `--owner NAME`, `--client NAME` | only that owner / client (case-insensitive) |
| `--status S[,S...]` | only these statuses (repeatable): `overdue`, `due_today`, `due_soon`, `on_track`, `completed` |
| `--soon-days N` | how many days ahead count as "due soon" (default 3) |
| `--sort due\|priority` | by due date (default), or high priority first |
| `--group-by owner\|client` | add a per-owner / per-client summary, most overdue first |
| `--format text\|json\|csv\|markdown\|ics` | output format; `ics` is a calendar file of open deadlines |
| `-o, --output FILE` | write to a file instead of the terminal |

## Run the web UI

```bash
pip install -r requirements.txt
python app.py
```

Then open http://127.0.0.1:5000 (add `?today=2026-12-12` to reproduce
the bundled sample mix on a later date).

The page shows each task's follow-up draft with a **Copy** button, a
filter bar (owner, client, status, due-soon window, sort, as-of date), a
per-owner or per-client breakdown, and export buttons for CSV, JSON,
Markdown and a calendar (`.ics`) file. Filters are plain query
parameters, so a filtered view can be bookmarked, e.g.
`/?owner=Bassam&status=overdue`.

You can also upload a different CSV to check it without replacing
`tasks.csv`. The upload is only processed in memory (max 1 MB) and is
never saved on the server.

## Task file format

`tasks.csv` columns: `id, client, task, owner, due_date (YYYY-MM-DD), status (open/done)`,
plus an optional `priority` column (`high` / `normal` / `low`; blank means
`normal`). High-priority tasks get a more urgent follow-up draft and sort
first with `--sort priority`. Header names are case-insensitive, a blank
status means `open`, and files saved from Excel (UTF-8 with BOM) work.

## Status rules

- `overdue` — due date is before today
- `due_today` — due today
- `due_soon` — due within the next 3 days (change with `--soon-days` or
  the web UI's "Due soon" field)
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
