from datetime import date
from pathlib import Path

from tracker import Task, load_tasks, summary

SAMPLE_TODAY = date(2027, 1, 16)  # bundled tasks.csv sample mix date


def test_summary_classifies_sample_tasks():
    tasks = load_tasks(Path(__file__).parents[1] / "tasks.csv")

    assert summary(tasks, SAMPLE_TODAY) == {
        "overdue": 2,
        "due_today": 0,
        "due_soon": 1,
        "on_track": 1,
        "completed": 1,
    }


def test_sample_task_statuses_and_follow_up():
    tasks = load_tasks(Path(__file__).parents[1] / "tasks.csv")
    today = SAMPLE_TODAY

    assert tasks[0].sla_status(today) == "overdue"
    assert "1 day(s) ago" in tasks[0].follow_up_draft(today)
    assert tasks[2].sla_status(today) == "due_soon"
    assert tasks[3].sla_status(today) == "on_track"
    assert tasks[4].sla_status(today) == "completed"
    assert tasks[4].follow_up_draft(today) == ""


def _task(due, done=False):
    return Task(id="1", client="Acme", task="Send report", owner="Bassam",
                due=due, done=done)


def test_due_today_and_due_soon_boundary():
    today = date(2026, 10, 28)
    assert _task(today).sla_status(today) == "due_today"
    assert "due today" in _task(today).follow_up_draft(today)
    assert _task(date(2026, 10, 31)).sla_status(today) == "due_soon"   # +3 days
    assert _task(date(2026, 11, 1)).sla_status(today) == "on_track"    # +4 days
    assert _task(date(2026, 11, 1)).follow_up_draft(today) == ""


def test_completed_past_due_is_not_overdue_and_empty_summary():
    today = date(2026, 10, 28)
    done = _task(date(2026, 10, 1), done=True)
    assert done.sla_status(today) == "completed"
    assert done.follow_up_draft(today) == ""
    assert summary([], today) == {"overdue": 0, "due_today": 0, "due_soon": 0,
                                   "on_track": 0, "completed": 0}


def test_load_tasks_status_case_and_fields(tmp_path):
    path = tmp_path / "tasks.csv"
    path.write_text(
        "id,client,task,owner,due_date,status\n"
        "9,Acme,Ship it,Bassam,2026-11-02,Done\n",
        encoding="utf-8")
    (task,) = load_tasks(str(path))
    assert task.done is True
    assert task.due == date(2026, 11, 2)
    assert task.client == "Acme"


def test_demo_tasks_are_relative_to_today():
    from tracker import demo_tasks

    expected = {"overdue": 2, "due_today": 1, "due_soon": 1,
                "on_track": 1, "completed": 1}
    # Same mix whatever "today" is, including long after the fixed
    # Jan 2027 dates in the bundled tasks.csv.
    for today in (date(2026, 10, 28), date(2026, 12, 12), date(2030, 1, 15)):
        tasks = demo_tasks(today)
        assert summary(tasks, today) == expected
        assert {t.sla_status(today) for t in tasks} == set(expected)
        assert any(t.due == today for t in tasks)


def test_main_demo_and_today_flags(capsys):
    import tracker

    tracker.main(["--demo", "--today", "2026-12-12"])
    out = capsys.readouterr().out
    assert "Today: 2026-12-12" in out
    assert ("Summary: 2 overdue, 1 due today, 1 due soon, 1 on track, "
            "1 completed") in out

    # --today also pins a real CSV to a reference date.
    csv_path = Path(__file__).parents[1] / "tasks.csv"
    tracker.main([str(csv_path), "--today", "2027-01-16"])
    out = capsys.readouterr().out
    assert "Today: 2027-01-16" in out
    assert "2 overdue" in out
    assert "1 due soon" in out


def test_load_tasks_rejects_malformed_rows(tmp_path):
    import pytest
    bad = tmp_path / "bad.csv"
    bad.write_text("id,client,task,owner,due_date,status\n"
                   "1,Acme,Ship,Bassam,not-a-date,open\n", encoding="utf-8")
    with pytest.raises(ValueError, match="row 2"):
        load_tasks(str(bad))
    bad.write_text("id,client\n1,Acme\n", encoding="utf-8")
    with pytest.raises(ValueError, match="missing CSV columns"):
        load_tasks(str(bad))
    bad.write_text("", encoding="utf-8")
    with pytest.raises(ValueError, match="missing CSV columns"):
        load_tasks(str(bad))
