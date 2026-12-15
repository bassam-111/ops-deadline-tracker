"""Ops Deadline Tracker — core logic.

Reads tasks from a CSV with columns: id, client, task, owner,
due_date (YYYY-MM-DD), status ('open' or 'done'), plus an optional
priority column (high / normal / low). Classifies each task by deadline,
drafts a short follow-up for anything that needs chasing, and can export
the result as text, JSON, CSV, Markdown or an iCalendar (.ics) file.

Run:  python tracker.py --demo          # sample tasks relative to today
      python tracker.py tasks.csv       # your own CSV, as of today
      python tracker.py tasks.csv --today 2026-10-28
      python tracker.py tasks.csv --owner Bassam --status overdue,due_soon
      python tracker.py tasks.csv --format ics --output deadlines.ics
"""
import argparse
import csv
import io
import json
import sys
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone

STATUSES = ("overdue", "due_today", "due_soon", "on_track", "completed")
PRIORITIES = ("high", "normal", "low")
PRIORITY_RANK = {name: rank for rank, name in enumerate(PRIORITIES)}
DEFAULT_SOON_DAYS = 3
FORMATS = ("text", "json", "csv", "markdown", "ics")
SORT_KEYS = ("due", "priority")
GROUP_FIELDS = ("owner", "client")

REQUIRED_COLUMNS = {"id", "client", "task", "owner", "due_date", "status"}
TASK_STATUS_VALUES = ("open", "done")
EXPORT_FIELDS = ("id", "client", "task", "owner", "priority", "due_date",
                 "status", "follow_up")


@dataclass
class Task:
    id: str
    client: str
    task: str
    owner: str
    due: date
    done: bool
    priority: str = "normal"

    def sla_status(self, today: date,
                   soon_days: int = DEFAULT_SOON_DAYS) -> str:
        if self.done:
            return "completed"
        if self.due < today:
            return "overdue"
        if self.due == today:
            return "due_today"
        if self.due <= today + timedelta(days=soon_days):
            return "due_soon"
        return "on_track"

    def follow_up_draft(self, today: date,
                        soon_days: int = DEFAULT_SOON_DAYS) -> str:
        status = self.sla_status(today, soon_days)
        if status == "overdue":
            days = (today - self.due).days
            draft = (f"Hi {self.client} team — following up on '{self.task}'. "
                     f"It was due {self.due} ({days} day(s) ago). "
                     f"Could you share an updated ETA today?")
        elif status == "due_today":
            draft = (f"Hi {self.client} team — quick check on '{self.task}', "
                     f"due today ({self.due}). Is it on track to close today?")
        elif status == "due_soon":
            draft = (f"Hi {self.client} team — '{self.task}' is due {self.due}. "
                     f"Just confirming there is nothing blocking it.")
        else:
            return ""
        if self.priority == "high":
            draft += (" This one is high priority on our side, so a quick "
                      "reply would be much appreciated.")
        return draft


# --------------------------------------------------------------------------
# Loading
# --------------------------------------------------------------------------

def parse_tasks(lines) -> list[Task]:
    """Parse task CSV from any iterable of lines (an open file, StringIO...).

    Header names are matched case-insensitively. Raises ValueError naming
    the row on bad input: missing columns, more fields than columns, an
    unparseable due_date, a status other than open/done, an unknown
    priority, or a duplicate id. A blank status means open and a blank
    or missing priority means normal.
    """
    reader = csv.DictReader(lines)
    fieldnames = [(name or "").strip().lower()
                  for name in reader.fieldnames or []]
    missing = REQUIRED_COLUMNS - set(fieldnames)
    if missing:
        raise ValueError(f"missing CSV columns: {', '.join(sorted(missing))}")
    reader.fieldnames = fieldnames

    tasks: list[Task] = []
    seen_ids: dict[str, int] = {}
    for row in reader:
        lineno = reader.line_num
        extra = row.pop(None, None)
        if extra and any((v or "").strip() for v in extra):
            raise ValueError(
                f"row {lineno}: more fields than columns "
                "(put values that contain commas in double quotes)")
        values = {key: (value or "").strip() for key, value in row.items()}
        if not any(values.values()):
            continue  # skip blank lines

        try:
            due = date.fromisoformat(values["due_date"])
        except ValueError:
            raise ValueError(
                f"row {lineno}: invalid due_date {values['due_date']!r} "
                "(expected YYYY-MM-DD)") from None

        status = values["status"].lower() or "open"
        if status not in TASK_STATUS_VALUES:
            raise ValueError(
                f"row {lineno}: invalid status {values['status']!r} "
                "(expected open or done)")

        priority = (values.get("priority") or "normal").lower()
        if priority not in PRIORITY_RANK:
            raise ValueError(
                f"row {lineno}: invalid priority {values['priority']!r} "
                f"(expected {', '.join(PRIORITIES)})")

        task_id = values["id"]
        if task_id in seen_ids:
            raise ValueError(
                f"row {lineno}: duplicate id {task_id!r} "
                f"(first used on row {seen_ids[task_id]})")
        if task_id:
            seen_ids[task_id] = lineno

        tasks.append(Task(id=task_id, client=values["client"],
                          task=values["task"], owner=values["owner"],
                          due=due, done=status == "done", priority=priority))
    return tasks


def load_tasks(path) -> list[Task]:
    """Load tasks from a CSV file, raising ValueError with the row on bad input.

    A UTF-8 byte-order mark (as written by Excel) is ignored.
    """
    with open(path, newline="", encoding="utf-8-sig") as f:
        return parse_tasks(f)


def demo_tasks(today: date) -> list[Task]:
    """Sample tasks dated relative to ``today``.

    The bundled tasks.csv has fixed Dec 2026 dates, so a few weeks
    later every open row reads as overdue. Demo tasks are generated
    relative to today instead, so the mix below (overdue, due today,
    due soon, on track, completed) looks the same whenever it is run.
    """
    rows = [
        # (id, client, task, owner, days from today, done, priority)
        ("1", "Acme Media", "Deliver edited property photos", "Bassam", -2, False, "high"),
        ("2", "Northwind Realty", "Confirm vendor invoice payment", "Bassam", -1, False, "normal"),
        ("3", "Harbor Homes", "Send weekly status report", "Bassam", 0, False, "normal"),
        ("4", "BluePeak Studios", "Close onboarding checklist", "Bassam", 2, False, "low"),
        ("5", "City Events Co", "Finalise attendee list", "Bassam", 7, False, "normal"),
        ("6", "Acme Media", "Archive completed shoot files", "Bassam", -5, True, "low"),
    ]
    return [Task(id=row_id, client=client, task=task, owner=owner,
                 due=today + timedelta(days=offset), done=done,
                 priority=priority)
            for row_id, client, task, owner, offset, done, priority in rows]


# --------------------------------------------------------------------------
# Filtering, sorting and summaries
# --------------------------------------------------------------------------

def parse_statuses(values) -> tuple[str, ...]:
    """Turn e.g. ["overdue,due soon", "on_track"] into validated statuses."""
    if isinstance(values, str):
        values = [values]
    found: list[str] = []
    for value in values:
        for part in (value or "").split(","):
            name = part.strip().lower().replace(" ", "_").replace("-", "_")
            if not name:
                continue
            if name not in STATUSES:
                raise ValueError(f"unknown status {part.strip()!r} "
                                 f"(choose from {', '.join(STATUSES)})")
            if name not in found:
                found.append(name)
    return tuple(found)


def filter_tasks(tasks, today: date, *, owner=None, client=None,
                 statuses=None, soon_days: int = DEFAULT_SOON_DAYS) -> list[Task]:
    """Keep tasks matching owner/client (case-insensitive) and statuses."""
    owner_key = owner.strip().casefold() if owner and owner.strip() else None
    client_key = client.strip().casefold() if client and client.strip() else None
    wanted = set(statuses) if statuses else None
    return [t for t in tasks
            if (owner_key is None or t.owner.casefold() == owner_key)
            and (client_key is None or t.client.casefold() == client_key)
            and (wanted is None or t.sla_status(today, soon_days) in wanted)]


def sort_tasks(tasks, by: str = "due") -> list[Task]:
    """Sort by due date (priority breaks ties) or by priority, then due date."""
    def rank(t):
        return PRIORITY_RANK.get(t.priority, PRIORITY_RANK["normal"])

    if by == "due":
        return sorted(tasks, key=lambda t: (t.due, rank(t)))
    if by == "priority":
        return sorted(tasks, key=lambda t: (rank(t), t.due))
    raise ValueError(f"unknown sort key {by!r} (choose from {', '.join(SORT_KEYS)})")


def summary(tasks, today: date, soon_days: int = DEFAULT_SOON_DAYS) -> dict:
    counts = dict.fromkeys(STATUSES, 0)
    for t in tasks:
        counts[t.sla_status(today, soon_days)] += 1
    return counts


def format_summary(counts: dict) -> str:
    """'2 overdue, 0 due today, 1 due soon, 1 on track, 1 completed'."""
    return ", ".join(f"{counts.get(s, 0)} {s.replace('_', ' ')}"
                     for s in STATUSES)


def summary_by(tasks, today: date, field: str,
               soon_days: int = DEFAULT_SOON_DAYS) -> dict:
    """Per-owner or per-client counts, most overdue first, then by name."""
    if field not in GROUP_FIELDS:
        raise ValueError(f"cannot group by {field!r} "
                         f"(choose from {', '.join(GROUP_FIELDS)})")
    groups: dict[str, dict] = {}
    for t in tasks:
        name = getattr(t, field) or "(none)"
        counts = groups.setdefault(name, dict.fromkeys(STATUSES, 0))
        counts[t.sla_status(today, soon_days)] += 1
    return dict(sorted(groups.items(),
                       key=lambda item: (-item[1]["overdue"], item[0].casefold())))


# --------------------------------------------------------------------------
# Output formats
# --------------------------------------------------------------------------

def task_rows(tasks, today: date, soon_days: int = DEFAULT_SOON_DAYS) -> list[dict]:
    return [{"id": t.id, "client": t.client, "task": t.task, "owner": t.owner,
             "priority": t.priority, "due_date": t.due.isoformat(),
             "status": t.sla_status(today, soon_days),
             "follow_up": t.follow_up_draft(today, soon_days)}
            for t in tasks]


def to_text(tasks, today: date, soon_days: int = DEFAULT_SOON_DAYS, *,
            total=None, group_by=None) -> str:
    head = f"Tasks: {len(tasks)}"
    if total is not None and total != len(tasks):
        head += f" (of {total})"
    head += f"  |  Today: {today}"
    if soon_days != DEFAULT_SOON_DAYS:
        head += f"  |  Due soon: within {soon_days} day(s)"
    lines = [head,
             "Summary: " + format_summary(summary(tasks, today, soon_days))]
    if group_by:
        lines += ["", f"By {group_by}:"]
        for name, counts in summary_by(tasks, today, group_by, soon_days).items():
            lines.append(f"  {name}: {format_summary(counts)}")
    lines.append("")
    if not tasks:
        lines.append("No tasks match.")
    for t in tasks:
        extra = f", priority: {t.priority}" if t.priority != "normal" else ""
        lines.append(f"[{t.sla_status(today, soon_days):>10}] {t.due}  "
                     f"{t.client} — {t.task} (owner: {t.owner}{extra})")
        draft = t.follow_up_draft(today, soon_days)
        if draft:
            lines.append(f"             Draft: {draft}")
    return "\n".join(lines) + "\n"


def to_json(tasks, today: date, soon_days: int = DEFAULT_SOON_DAYS) -> str:
    payload = {"today": today.isoformat(), "soon_days": soon_days,
               "summary": summary(tasks, today, soon_days),
               "tasks": task_rows(tasks, today, soon_days)}
    return json.dumps(payload, indent=2, ensure_ascii=False) + "\n"


def to_csv(tasks, today: date, soon_days: int = DEFAULT_SOON_DAYS) -> str:
    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=EXPORT_FIELDS, lineterminator="\n")
    writer.writeheader()
    writer.writerows(task_rows(tasks, today, soon_days))
    return out.getvalue()


def _md_cell(value: str) -> str:
    return value.replace("|", "\\|").replace("\r", " ").replace("\n", " ")


def to_markdown(tasks, today: date, soon_days: int = DEFAULT_SOON_DAYS) -> str:
    lines = [f"**Deadlines as of {today}:** "
             + format_summary(summary(tasks, today, soon_days)),
             "",
             "| Due | Status | Priority | Client | Task | Owner | Follow-up |",
             "|---|---|---|---|---|---|---|"]
    for row in task_rows(tasks, today, soon_days):
        cells = [row["due_date"], row["status"].replace("_", " "),
                 row["priority"], row["client"], row["task"], row["owner"],
                 row["follow_up"]]
        lines.append("| " + " | ".join(_md_cell(c) for c in cells) + " |")
    return "\n".join(lines) + "\n"


def _ics_text(value: str) -> str:
    return (value.replace("\\", "\\\\").replace(";", "\\;")
            .replace(",", "\\,").replace("\r\n", "\\n").replace("\n", "\\n"))


def _ics_fold(line: str) -> str:
    """Fold a content line at 75 octets (RFC 5545 section 3.1)."""
    parts, current, size = [], "", 0
    for ch in line:
        width = len(ch.encode("utf-8"))
        limit = 74 if parts else 75  # continuation lines start with a space
        if size + width > limit:
            parts.append(current)
            current, size = "", 0
        current += ch
        size += width
    parts.append(current)
    return "\r\n ".join(parts)


ICS_PRIORITY = {"high": 1, "normal": 5, "low": 9}  # RFC 5545: 1 = highest


def to_ics(tasks, today: date, soon_days: int = DEFAULT_SOON_DAYS,
           now: datetime | None = None) -> str:
    """An iCalendar file with one all-day event per open task."""
    stamp = (now or datetime.now(timezone.utc)).strftime("%Y%m%dT%H%M%SZ")
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0",
             "PRODID:-//ops-deadline-tracker//EN", "CALSCALE:GREGORIAN",
             "X-WR-CALNAME:Ops deadlines"]
    for index, t in enumerate(tasks, start=1):
        if t.done:
            continue
        uid = f"task-{t.id or index}-{t.due:%Y%m%d}@ops-deadline-tracker"
        title = f"{t.client}: {t.task}"
        ics_priority = ICS_PRIORITY.get(t.priority, 5)
        description = (f"Owner: {t.owner}\nPriority: {t.priority}\n"
                       f"Status on {today}: "
                       f"{t.sla_status(today, soon_days).replace('_', ' ')}")
        lines += ["BEGIN:VEVENT",
                  f"UID:{_ics_text(uid)}",
                  f"DTSTAMP:{stamp}",
                  f"DTSTART;VALUE=DATE:{t.due:%Y%m%d}",
                  f"DTEND;VALUE=DATE:{t.due + timedelta(days=1):%Y%m%d}",
                  f"SUMMARY:{_ics_text(title)}",
                  f"DESCRIPTION:{_ics_text(description)}",
                  f"PRIORITY:{ics_priority}",
                  "END:VEVENT"]
    lines.append("END:VCALENDAR")
    return "\r\n".join(_ics_fold(line) for line in lines) + "\r\n"


def render(fmt: str, tasks, today: date, soon_days: int = DEFAULT_SOON_DAYS,
           *, total=None, group_by=None) -> str:
    if fmt == "text":
        return to_text(tasks, today, soon_days, total=total, group_by=group_by)
    if fmt == "json":
        return to_json(tasks, today, soon_days)
    if fmt == "csv":
        return to_csv(tasks, today, soon_days)
    if fmt == "markdown":
        return to_markdown(tasks, today, soon_days)
    if fmt == "ics":
        return to_ics(tasks, today, soon_days)
    raise ValueError(f"unknown format {fmt!r} (choose from {', '.join(FORMATS)})")


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------

def _write(text: str, output) -> None:
    if output:
        with open(output, "w", encoding="utf-8", newline="") as f:
            f.write(text)
        return
    if "\r\n" in text and hasattr(sys.stdout, "buffer"):
        # Write CRLF output (.ics) as-is; text mode would double the \r on Windows.
        sys.stdout.flush()
        sys.stdout.buffer.write(text.encode("utf-8"))
        sys.stdout.buffer.flush()
    else:
        sys.stdout.write(text)


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(
        description="Classify tasks by deadline and draft follow-ups.")
    parser.add_argument("path", nargs="?", default="tasks.csv",
                        help="CSV file to read (default: tasks.csv); "
                             "ignored with --demo")
    parser.add_argument("--demo", action="store_true",
                        help="use sample tasks dated relative to today "
                             "instead of reading a CSV file")
    parser.add_argument("--today", default=None, metavar="YYYY-MM-DD",
                        help="reference date (default: today)")
    parser.add_argument("--owner", help="only tasks for this owner "
                                        "(case-insensitive)")
    parser.add_argument("--client", help="only tasks for this client "
                                         "(case-insensitive)")
    parser.add_argument("--status", action="append", default=[],
                        metavar="STATUS[,STATUS...]",
                        help="only these statuses: " + ", ".join(STATUSES))
    parser.add_argument("--soon-days", type=int, default=DEFAULT_SOON_DAYS,
                        metavar="N",
                        help="days ahead that count as due soon "
                             f"(default: {DEFAULT_SOON_DAYS})")
    parser.add_argument("--sort", choices=SORT_KEYS, default="due",
                        help="order tasks by due date or by priority "
                             "(default: due)")
    parser.add_argument("--group-by", choices=GROUP_FIELDS,
                        help="also print a summary per owner or client "
                             "(text format only)")
    parser.add_argument("--format", choices=FORMATS, default="text",
                        help="output format (default: text)")
    parser.add_argument("-o", "--output", metavar="FILE",
                        help="write to FILE instead of standard output")
    args = parser.parse_args(argv)

    try:
        today = date.fromisoformat(args.today) if args.today else date.today()
    except ValueError:
        parser.error(f"invalid --today date {args.today!r} "
                     "(expected YYYY-MM-DD)")
    if args.soon_days < 0:
        parser.error("--soon-days must be 0 or more")
    if args.group_by and args.format != "text":
        parser.error("--group-by only works with --format text")
    try:
        statuses = parse_statuses(args.status)
    except ValueError as exc:
        parser.error(str(exc))
    try:
        tasks = demo_tasks(today) if args.demo else load_tasks(args.path)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))

    shown = sort_tasks(filter_tasks(tasks, today, owner=args.owner,
                                    client=args.client, statuses=statuses,
                                    soon_days=args.soon_days), args.sort)
    text = render(args.format, shown, today, args.soon_days,
                  total=len(tasks), group_by=args.group_by)
    try:
        _write(text, args.output)
    except OSError as exc:
        parser.error(f"could not write {args.output}: {exc}")


if __name__ == "__main__":
    main()
