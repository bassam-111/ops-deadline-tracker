"""Flask UI for the Ops Deadline Tracker. Run: python app.py, then open http://127.0.0.1:5000

Query parameters (all optional; the filter form fills them in):
  today=YYYY-MM-DD   reference date            soon_days=N    due-soon window
  owner=NAME         only this owner           client=NAME    only this client
  status=overdue,due_soon  only these statuses sort=due|priority
  group_by=owner|client    breakdown table
GET /export?format=json|csv|markdown|ics takes the same parameters.
An uploaded CSV is checked in memory and is never saved on the server.
"""
import io
from datetime import date
from pathlib import Path

from flask import Flask, Response, abort, render_template_string, request

from tracker import (DEFAULT_SOON_DAYS, GROUP_FIELDS, SORT_KEYS, STATUSES,
                     filter_tasks, load_tasks, parse_statuses,
                     parse_tasks, render, sort_tasks, summary, summary_by)

TASKS_PATH = Path(__file__).resolve().parent / "tasks.csv"
MAX_UPLOAD_BYTES = 1024 * 1024
EXPORTS = {  # format -> (mimetype, download filename)
    "json": ("application/json", "tasks.json"),
    "csv": ("text/csv", "tasks.csv"),
    "markdown": ("text/markdown", "tasks.md"),
    "ics": ("text/calendar", "deadlines.ics"),
}

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = MAX_UPLOAD_BYTES

TEMPLATE = """<!doctype html>
<html lang="en">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Ops Deadline Tracker</title>
<style>
body{font-family:system-ui,sans-serif;margin:2rem;color:#111827}
h1{margin-bottom:.25rem} h2{margin:1.75rem 0 .5rem;font-size:1.1rem}
.muted{color:#6b7280}
.error{background:#fef2f2;color:#991b1b;border:1px solid #fecaca;padding:.5rem .75rem}
form{margin:1rem 0;display:flex;flex-wrap:wrap;gap:.75rem 1rem;align-items:end}
form label{display:flex;flex-direction:column;font-size:.85rem;gap:.2rem}
fieldset{border:1px solid #d1d5db;padding:.25rem .6rem;font-size:.85rem}
fieldset label{display:inline;margin-right:.5rem}
table{border-collapse:collapse}
th,td{border:1px solid #d1d5db;padding:.4rem .6rem;text-align:left;vertical-align:top}
th{background:#f3f4f6}
.chips span{display:inline-block;margin:0 .4rem .4rem 0;padding:.15rem .6rem;border-radius:999px;background:#f3f4f6}
.overdue{color:#b91c1c;font-weight:bold} .due_today{color:#b45309;font-weight:bold}
.due_soon{color:#92400e} .on_track{color:#166534} .completed{color:#6b7280}
.priority-high{color:#b91c1c;font-weight:bold} .priority-low{color:#6b7280}
.draft{max-width:34rem} .draft p{margin:0 0 .35rem}
</style>

<h1>Ops Deadline Tracker</h1>
<p class="muted">Source: <strong>{{ source_name }}</strong> · as of {{ today }} ·
  due soon = within {{ opts.soon_days }} day(s)</p>
{% if error %}<p class="error" role="alert">{{ error }}</p>{% endif %}

<form method="post" enctype="multipart/form-data" action="{{ url_for('index') }}">
  {% if opts.today_raw %}<input type="hidden" name="today" value="{{ opts.today_raw }}">{% endif %}
  <input type="hidden" name="soon_days" value="{{ opts.soon_days }}">
  <label>Check a different CSV (not saved)
    <input type="file" name="file" accept=".csv,text/csv" required></label>
  <button>Upload</button>
  {% if csv_text is not none %}<a href="{{ url_for('index') }}">Back to tasks.csv</a>{% endif %}
</form>

<form method="{{ 'post' if csv_text is not none else 'get' }}" action="{{ url_for('index') }}">
  {% if csv_text is not none %}
  <textarea name="csv_text" hidden>{{ csv_text }}</textarea>
  <input type="hidden" name="source" value="{{ source_name }}">
  {% endif %}
  <label>Owner <select name="owner"><option value="">All</option>
    {% for name in owners %}<option{% if name|lower == opts.owner|lower %} selected{% endif %}>{{ name }}</option>{% endfor %}
  </select></label>
  <label>Client <select name="client"><option value="">All</option>
    {% for name in clients %}<option{% if name|lower == opts.client|lower %} selected{% endif %}>{{ name }}</option>{% endfor %}
  </select></label>
  <fieldset><legend>Status</legend>
    {% for s in statuses %}<label><input type="checkbox" name="status" value="{{ s }}"
      {% if s in opts.statuses %}checked{% endif %}> {{ s|replace('_', ' ') }}</label>{% endfor %}
  </fieldset>
  <label>Due soon (days) <input type="number" name="soon_days" min="0" max="365"
    value="{{ opts.soon_days }}" style="width:5rem"></label>
  <label>Sort <select name="sort">
    {% for key in sort_keys %}<option{% if key == opts.sort %} selected{% endif %}>{{ key }}</option>{% endfor %}
  </select></label>
  <label>Breakdown by <select name="group_by">
    {% for key in group_fields %}<option{% if key == opts.group_by %} selected{% endif %}>{{ key }}</option>{% endfor %}
  </select></label>
  <label>As of <input type="date" name="today" value="{{ opts.today_raw }}"></label>
  <button>Apply</button>
  <span>Export:
    <button name="format" value="csv" formaction="{{ url_for('export') }}">CSV</button>
    <button name="format" value="json" formaction="{{ url_for('export') }}">JSON</button>
    <button name="format" value="markdown" formaction="{{ url_for('export') }}">Markdown</button>
    <button name="format" value="ics" formaction="{{ url_for('export') }}">Calendar (.ics)</button>
  </span>
</form>

<p class="chips" aria-label="Summary">{% for s in statuses %}<span class="{{ s }}">{{ counts[s] }} {{ s|replace('_', ' ') }}</span>{% endfor %}
  {% if rows|length != total %}<span class="muted">showing {{ rows|length }} of {{ total }}</span>{% endif %}</p>

<h2>Tasks</h2>
{% if rows %}
<table>
<tr><th>Due</th><th>Priority</th><th>Client</th><th>Task</th><th>Owner</th><th>Status</th><th>Follow-up</th></tr>
{% for row in rows %}<tr>
  <td>{{ row.task.due }}</td>
  <td class="priority-{{ row.task.priority }}">{{ row.task.priority }}</td>
  <td>{{ row.task.client }}</td><td>{{ row.task.task }}</td><td>{{ row.task.owner }}</td>
  <td class="{{ row.status }}">{{ row.status|replace('_', ' ') }}</td>
  <td class="draft">{% if row.draft %}<p>{{ row.draft }}</p>
    <button type="button" class="copy" data-text="{{ row.draft }}">Copy</button>{% endif %}</td>
</tr>{% endfor %}
</table>
{% else %}<p class="muted">No tasks match these filters.</p>{% endif %}

<h2>By {{ opts.group_by }}</h2>
{% if groups %}
<table>
<tr><th>{{ opts.group_by|capitalize }}</th>{% for s in statuses %}<th>{{ s|replace('_', ' ') }}</th>{% endfor %}</tr>
{% for name, group_counts in groups.items() %}<tr><td>{{ name }}</td>
  {% for s in statuses %}<td{% if group_counts[s] and s in ('overdue', 'due_today') %} class="{{ s }}"{% endif %}>{{ group_counts[s] }}</td>{% endfor %}</tr>{% endfor %}
</table>
{% else %}<p class="muted">Nothing to break down.</p>{% endif %}

<script>
document.addEventListener("click", function (event) {
  var button = event.target.closest("button.copy");
  if (!button) return;
  var done = function (label) {
    button.textContent = label;
    setTimeout(function () { button.textContent = "Copy"; }, 1500);
  };
  if (navigator.clipboard) {
    navigator.clipboard.writeText(button.dataset.text)
      .then(function () { done("Copied"); }, function () { done("Copy failed"); });
  } else {  // no clipboard API: select the text so it can be copied by hand
    var range = document.createRange();
    range.selectNodeContents(button.previousElementSibling);
    var selection = window.getSelection();
    selection.removeAllRanges();
    selection.addRange(range);
  }
});
</script>
</html>
"""


def _options() -> dict:
    """Read and validate filter parameters from the query string or form."""
    values = request.values
    today_raw = (values.get("today") or "").strip()
    try:
        today = date.fromisoformat(today_raw) if today_raw else date.today()
    except ValueError:
        abort(400, "today must be YYYY-MM-DD")
    soon_raw = (values.get("soon_days") or "").strip()
    try:
        soon_days = int(soon_raw) if soon_raw else DEFAULT_SOON_DAYS
    except ValueError:
        abort(400, "soon_days must be a whole number")
    if not 0 <= soon_days <= 365:
        abort(400, "soon_days must be between 0 and 365")
    try:
        statuses = parse_statuses(values.getlist("status"))
    except ValueError as exc:
        abort(400, str(exc))
    sort = values.get("sort") or "due"
    if sort not in SORT_KEYS:
        abort(400, f"sort must be one of: {', '.join(SORT_KEYS)}")
    group_by = values.get("group_by") or "owner"
    if group_by not in GROUP_FIELDS:
        abort(400, f"group_by must be one of: {', '.join(GROUP_FIELDS)}")
    return {"today": today, "today_raw": today_raw, "soon_days": soon_days,
            "owner": (values.get("owner") or "").strip(),
            "client": (values.get("client") or "").strip(),
            "statuses": statuses, "sort": sort, "group_by": group_by}


def _load_source():
    """Return (tasks, source label, uploaded CSV text or None, error or None)."""
    upload = request.files.get("file")
    if upload and upload.filename:
        label = upload.filename
        try:
            text = upload.read().decode("utf-8-sig")
        except UnicodeDecodeError:
            return [], label, None, f"Could not read {label}: it is not UTF-8 text."
    elif request.method == "POST" and request.form.get("csv_text"):
        text = request.form["csv_text"]
        label = request.form.get("source") or "uploaded file"
    else:
        try:
            return load_tasks(TASKS_PATH), "tasks.csv", None, None
        except (OSError, ValueError) as exc:
            abort(500, f"Could not load tasks.csv: {exc}")
    try:
        return parse_tasks(io.StringIO(text, newline="")), label, text, None
    except ValueError as exc:
        return [], label, None, f"Could not read {label}: {exc}"


def _unique(names) -> list[str]:
    seen = {}
    for name in names:
        if name:
            seen.setdefault(name.casefold(), name)
    return sorted(seen.values(), key=str.casefold)


def _shown(tasks, opts):
    return sort_tasks(filter_tasks(tasks, opts["today"], owner=opts["owner"],
                                   client=opts["client"],
                                   statuses=opts["statuses"],
                                   soon_days=opts["soon_days"]), opts["sort"])


@app.route("/", methods=["GET", "POST"])
def index():
    opts = _options()
    tasks, source, csv_text, error = _load_source()
    today, soon_days = opts["today"], opts["soon_days"]
    shown = _shown(tasks, opts)
    rows = [{"task": t, "status": t.sla_status(today, soon_days),
             "draft": t.follow_up_draft(today, soon_days)} for t in shown]
    html = render_template_string(
        TEMPLATE, opts=opts, today=today, source_name=source, csv_text=csv_text,
        error=error, rows=rows, total=len(tasks),
        counts=summary(shown, today, soon_days),
        groups=summary_by(shown, today, opts["group_by"], soon_days),
        owners=_unique(t.owner for t in tasks),
        clients=_unique(t.client for t in tasks),
        statuses=STATUSES, sort_keys=SORT_KEYS, group_fields=GROUP_FIELDS)
    return html, 400 if error else 200


@app.route("/export", methods=["GET", "POST"])
def export():
    fmt = request.values.get("format", "")
    if fmt not in EXPORTS:
        abort(400, f"format must be one of: {', '.join(EXPORTS)}")
    opts = _options()
    tasks, _source, _csv_text, error = _load_source()
    if error:
        abort(400, error)
    body = render(fmt, _shown(tasks, opts), opts["today"], opts["soon_days"])
    mimetype, filename = EXPORTS[fmt]
    return Response(body, mimetype=mimetype,
                    headers={"Content-Disposition":
                             f'attachment; filename="{filename}"'})


if __name__ == "__main__":
    app.run(debug=False)
