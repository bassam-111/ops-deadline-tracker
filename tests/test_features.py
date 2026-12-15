"""Tests for validation, filtering, sorting, summaries, exports and CLI flags."""
import csv
import io
import json
from datetime import date, datetime, timezone
from pathlib import Path

import pytest

import tracker
from tracker import (Task, filter_tasks, format_summary, load_tasks,
                     parse_statuses, parse_tasks, sort_tasks, summary,
                     summary_by, to_csv, to_ics, to_json, to_markdown)

HEADER = "id,client,task,owner,due_date,status\n"
TODAY = date(2026, 12, 12)
SAMPLE_TODAY = date(2027, 1, 16)  # bundled tasks.csv sample mix date
SAMPLE = Path(__file__).parents[1] / "tasks.csv"


def _parse(text):
    return parse_tasks(io.StringIO(text, newline=""))


def _task(id="1", client="Acme", owner="Bassam", due=TODAY, done=False,
          priority="normal", task="Send report"):
    return Task(id=id, client=client, task=task, owner=owner, due=due,
                done=done, priority=priority)


# --- validation -----------------------------------------------------------

@pytest.mark.parametrize("status", ["dnoe", "closed", "in progress"])
def test_unknown_status_is_rejected_with_row_number(status):
    with pytest.raises(ValueError, match=r"row 3: invalid status"):
        _parse(HEADER + "1,Acme,Ship,Bassam,2026-12-01,open\n"
                        f"2,Acme,Ship,Bassam,2026-12-01,{status}\n")


def test_blank_status_means_open_and_status_is_case_insensitive():
    open_task, done_task = _parse(HEADER + "1,Acme,Ship,Bassam,2026-12-01,\n"
                                           "2,Acme,Ship,Bassam,2026-12-01, DONE \n")
    assert open_task.done is False
    assert done_task.done is True


def test_duplicate_ids_are_rejected():
    with pytest.raises(ValueError, match=r"row 3: duplicate id '7' \(first used on row 2\)"):
        _parse(HEADER + "7,Acme,Ship,Bassam,2026-12-01,open\n"
                        "7,Acme,Other,Bassam,2026-12-02,open\n")


def test_extra_fields_are_reported_not_a_traceback():
    with pytest.raises(ValueError, match="row 2: more fields than columns"):
        _parse(HEADER + "1,Acme,Ship, then invoice,Bassam,2026-12-01,open\n")


def test_trailing_empty_fields_are_ignored():
    (task,) = _parse(HEADER + "1,Acme,Ship,Bassam,2026-12-01,open,,\n")
    assert task.task == "Ship"


def test_row_numbers_count_blank_lines():
    with pytest.raises(ValueError, match="row 4"):
        _parse(HEADER + "1,Acme,Ship,Bassam,2026-12-01,open\n\n"
                        "2,Acme,Ship,Bassam,someday,open\n")


def test_priority_column_is_optional_and_validated():
    (task,) = _parse(HEADER + "1,Acme,Ship,Bassam,2026-12-01,open\n")
    assert task.priority == "normal"
    high, blank = _parse("id,client,task,owner,due_date,status,priority\n"
                         "1,Acme,Ship,Bassam,2026-12-01,open,High\n"
                         "2,Acme,Ship,Bassam,2026-12-01,open,\n")
    assert (high.priority, blank.priority) == ("high", "normal")
    with pytest.raises(ValueError, match="row 2: invalid priority 'urgent'"):
        _parse("id,client,task,owner,due_date,status,priority\n"
               "1,Acme,Ship,Bassam,2026-12-01,open,urgent\n")


def test_excel_bom_and_header_case_are_accepted(tmp_path):
    path = tmp_path / "excel.csv"
    path.write_text("ID,Client,Task,Owner,Due_Date,Status\n"
                    "1,Acme,Ship,Bassam,2026-12-01,open\n", encoding="utf-8-sig")
    (task,) = load_tasks(path)
    assert task.id == "1" and task.client == "Acme"


# --- due-soon window, priority drafts ------------------------------------

def test_soon_days_window_is_configurable():
    task = _task(due=date(2026, 12, 17))  # 5 days ahead
    assert task.sla_status(TODAY) == "on_track"
    assert task.sla_status(TODAY, soon_days=5) == "due_soon"
    assert task.follow_up_draft(TODAY, soon_days=5) != ""
    assert _task(due=date(2026, 12, 13)).sla_status(TODAY, soon_days=0) == "on_track"


def test_high_priority_draft_sounds_more_urgent():
    normal = _task(due=date(2026, 12, 10)).follow_up_draft(TODAY)
    high = _task(due=date(2026, 12, 10), priority="high").follow_up_draft(TODAY)
    assert high.startswith(normal)
    assert "high priority" in high
    assert _task(due=date(2027, 1, 1), priority="high").follow_up_draft(TODAY) == ""


# --- filtering, sorting, summaries ----------------------------------------

def test_parse_statuses():
    assert parse_statuses(["overdue,due soon", "due-today", "overdue"]) == (
        "overdue", "due_soon", "due_today")
    assert parse_statuses("") == ()
    with pytest.raises(ValueError, match="unknown status 'late'"):
        parse_statuses(["late"])


def test_filter_by_owner_client_and_status():
    tasks = [_task(id="1", owner="Bassam", client="Acme", due=date(2026, 12, 1)),
             _task(id="2", owner="Sara", client="Acme", due=date(2026, 12, 13)),
             _task(id="3", owner="sara", client="Harbor", due=date(2027, 1, 1))]
    ids = lambda ts: [t.id for t in ts]
    assert ids(filter_tasks(tasks, TODAY, owner="SARA")) == ["2", "3"]
    assert ids(filter_tasks(tasks, TODAY, client="acme")) == ["1", "2"]
    assert ids(filter_tasks(tasks, TODAY, statuses=("overdue", "on_track"))) == ["1", "3"]
    assert ids(filter_tasks(tasks, TODAY, owner="sara", client="harbor")) == ["3"]
    assert ids(filter_tasks(tasks, TODAY, owner="  ")) == ["1", "2", "3"]


def test_sort_by_due_and_by_priority():
    tasks = [_task(id="a", due=date(2026, 12, 20), priority="high"),
             _task(id="b", due=date(2026, 12, 10), priority="low"),
             _task(id="c", due=date(2026, 12, 10), priority="high")]
    assert [t.id for t in sort_tasks(tasks)] == ["c", "b", "a"]
    assert [t.id for t in sort_tasks(tasks, "priority")] == ["c", "a", "b"]
    with pytest.raises(ValueError):
        sort_tasks(tasks, "owner")


def test_format_summary_is_readable():
    assert format_summary(summary(load_tasks(SAMPLE), SAMPLE_TODAY)) == (
        "2 overdue, 0 due today, 1 due soon, 1 on track, 1 completed")


def test_summary_by_owner_puts_most_overdue_first():
    tasks = [_task(id="1", owner="Bassam", due=date(2027, 1, 1)),
             _task(id="2", owner="Sara", due=date(2026, 12, 1)),
             _task(id="3", owner="Sara", due=date(2026, 12, 2)),
             _task(id="4", owner="", due=date(2026, 12, 2), done=True)]
    groups = summary_by(tasks, TODAY, "owner")
    assert list(groups) == ["Sara", "(none)", "Bassam"]
    assert groups["Sara"]["overdue"] == 2
    assert groups["Bassam"]["on_track"] == 1
    with pytest.raises(ValueError):
        summary_by(tasks, TODAY, "priority")


# --- exports --------------------------------------------------------------

def test_json_export():
    data = json.loads(to_json(load_tasks(SAMPLE), SAMPLE_TODAY))
    assert data["today"] == "2027-01-16"
    assert data["summary"]["overdue"] == 2
    first = data["tasks"][0]
    assert first["status"] == "overdue" and first["priority"] == "high"
    assert "high priority" in first["follow_up"]


def test_csv_export_round_trips():
    rows = list(csv.DictReader(io.StringIO(to_csv(load_tasks(SAMPLE), SAMPLE_TODAY))))
    assert len(rows) == 5
    assert set(rows[0]) == set(tracker.EXPORT_FIELDS)
    assert rows[4]["status"] == "completed" and rows[4]["follow_up"] == ""


def test_markdown_export_escapes_pipes():
    md = to_markdown([_task(task="Fix A | B", due=date(2026, 12, 1))], TODAY)
    assert "**Deadlines as of 2026-12-12:** 1 overdue" in md
    assert "Fix A \\| B" in md
    assert md.count("\n") == 5  # summary, blank, header, rule, one row


def test_ics_export():
    tasks = [_task(id="1", client="Acme, Inc.", task="Ship; then bill",
                   due=date(2026, 12, 10), priority="high"),
             _task(id="2", due=date(2026, 12, 1), done=True),
             _task(id="3", task="x" * 120, due=date(2026, 12, 20))]
    ics = to_ics(tasks, TODAY, now=datetime(2026, 12, 12, 9, 0, tzinfo=timezone.utc))
    assert ics.startswith("BEGIN:VCALENDAR\r\n") and ics.endswith("END:VCALENDAR\r\n")
    assert ics.count("BEGIN:VEVENT") == 2  # completed task skipped
    assert "SUMMARY:Acme\\, Inc.: Ship\\; then bill\r\n" in ics
    assert "DTSTART;VALUE=DATE:20261210\r\nDTEND;VALUE=DATE:20261211" in ics
    assert "PRIORITY:1" in ics
    assert "DTSTAMP:20261212T090000Z" in ics
    assert "\n" not in ics.replace("\r\n", "")  # only CRLF line breaks
    assert all(len(line.encode()) <= 75 for line in ics.split("\r\n"))
    unfolded = ics.replace("\r\n ", "")
    assert "SUMMARY:Acme: " + "x" * 120 in unfolded


# --- CLI flags ------------------------------------------------------------

def _cli(capsys, *args):
    tracker.main([str(SAMPLE), "--today", "2027-01-16", *args])
    return capsys.readouterr().out


def test_cli_filters_and_group_by(capsys):
    out = _cli(capsys, "--status", "overdue", "--group-by", "client")
    assert "Tasks: 2 (of 5)" in out
    assert "Summary: 2 overdue, 0 due today" in out
    assert "By client:" in out and "  Acme Media: 1 overdue" in out
    assert "Harbor Homes" not in out.split("By client:")[1].split("\n\n")[1]

    out = _cli(capsys, "--client", "harbor homes")
    assert "Tasks: 1 (of 5)" in out and "Harbor Homes" in out


def test_cli_soon_days_and_sort(capsys):
    out = _cli(capsys, "--soon-days", "10")
    assert "Due soon: within 10 day(s)" in out
    assert "2 due soon" in out

    out = _cli(capsys, "--sort", "priority")
    task_lines = [l for l in out.splitlines() if l.startswith("[")]
    assert "priority: high" in task_lines[0]
    assert "priority: low" in task_lines[-1]


def test_cli_formats_and_output_file(capsys, tmp_path):
    data = json.loads(_cli(capsys, "--format", "json", "--owner", "Bassam"))
    assert len(data["tasks"]) == 5

    target = tmp_path / "deadlines.ics"
    assert _cli(capsys, "--format", "ics", "--output", str(target)) == ""
    assert target.read_bytes().count(b"BEGIN:VEVENT") == 4
    assert b"\r\r\n" not in target.read_bytes()


@pytest.mark.parametrize("args, message", [
    (["--status", "late"], "unknown status"),
    (["--soon-days", "-1"], "--soon-days must be 0 or more"),
    (["--format", "json", "--group-by", "owner"], "--group-by only works"),
])
def test_cli_rejects_bad_options(capsys, args, message):
    with pytest.raises(SystemExit):
        _cli(capsys, *args)
    assert message in capsys.readouterr().err
