"""Tests for the Flask web UI."""
import io
import json
import os

import pytest

from app import app

SAMPLE_DAY = "2026-12-12"


@pytest.fixture
def client():
    app.config["TESTING"] = True
    with app.test_client() as test_client:
        yield test_client


def _upload(client, text, filename="mine.csv", **extra):
    data = {"file": (io.BytesIO(text.encode("utf-8")), filename), **extra}
    return client.post("/", data=data, content_type="multipart/form-data")


def test_index_shows_summary_drafts_and_breakdown(client):
    resp = client.get(f"/?today={SAMPLE_DAY}")
    html = resp.get_data(as_text=True)
    assert resp.status_code == 200
    assert "2 overdue" in html and "1 due soon" in html
    assert "following up on &#39;Deliver edited property photos&#39;" in html
    assert 'class="copy"' in html
    assert "<h2>By owner</h2>" in html


def test_index_works_from_another_working_directory(client, tmp_path):
    old = os.getcwd()
    os.chdir(tmp_path)
    try:
        assert client.get(f"/?today={SAMPLE_DAY}").status_code == 200
    finally:
        os.chdir(old)


def test_filters_via_query_string(client):
    html = client.get(f"/?today={SAMPLE_DAY}&status=overdue&status=due_soon"
                      "&client=acme+media").get_data(as_text=True)
    assert "showing 1 of 5" in html
    assert "Deliver edited property photos" in html
    assert "Send weekly status report" not in html

    html = client.get(f"/?today={SAMPLE_DAY}&soon_days=10&group_by=client"
                      ).get_data(as_text=True)
    assert "2 due soon" in html and "<h2>By client</h2>" in html


@pytest.mark.parametrize("query", ["today=12/12/2026", "soon_days=abc",
                                   "soon_days=-1", "status=late",
                                   "sort=owner", "group_by=priority"])
def test_bad_parameters_return_400(client, query):
    assert client.get(f"/?{query}").status_code == 400


def test_export_formats(client):
    resp = client.get(f"/export?format=json&today={SAMPLE_DAY}&status=overdue")
    assert resp.status_code == 200
    assert resp.headers["Content-Disposition"] == 'attachment; filename="tasks.json"'
    assert len(json.loads(resp.get_data(as_text=True))["tasks"]) == 2

    resp = client.get(f"/export?format=ics&today={SAMPLE_DAY}")
    assert resp.mimetype == "text/calendar"
    assert resp.get_data(as_text=True).count("BEGIN:VEVENT") == 4

    assert client.get(f"/export?format=csv&today={SAMPLE_DAY}").mimetype == "text/csv"
    assert client.get(f"/export?format=markdown").mimetype == "text/markdown"
    assert client.get("/export?format=pdf").status_code == 400


def test_upload_csv_is_shown_and_filterable(client):
    text = ("id,client,task,owner,due_date,status\n"
            "1,Zeta Corp,Review <contract>,Sara,2026-12-01,open\n"
            "2,Zeta Corp,Book venue,Omar,2026-12-30,open\n")
    resp = _upload(client, text, today=SAMPLE_DAY)
    html = resp.get_data(as_text=True)
    assert resp.status_code == 200
    assert "Source: <strong>mine.csv</strong>" in html
    assert "<td>Review &lt;contract&gt;</td>" in html  # escaped, not raw HTML
    assert "1 overdue" in html

    # Filtering the uploaded data re-posts its text; nothing is stored server-side.
    resp = client.post("/", data={"csv_text": text, "source": "mine.csv",
                                  "owner": "omar", "today": SAMPLE_DAY})
    html = resp.get_data(as_text=True)
    assert "<td>Book venue</td>" in html
    assert "<td>Review &lt;contract&gt;</td>" not in html

    resp = client.post("/export", data={"csv_text": text, "format": "csv",
                                        "today": SAMPLE_DAY})
    assert "Zeta Corp" in resp.get_data(as_text=True)


def test_bad_upload_shows_error(client):
    resp = _upload(client, "id,client,task,owner,due_date,status\n"
                           "1,Acme,Ship,Bassam,2026-12-01,dnoe\n")
    assert resp.status_code == 400
    assert "row 2: invalid status" in resp.get_data(as_text=True)

    resp = client.post("/", data={"file": (io.BytesIO(b"\xff\xfe\x00bad"), "x.csv")},
                       content_type="multipart/form-data")
    assert resp.status_code == 400
    assert "not UTF-8" in resp.get_data(as_text=True)


def test_upload_size_limit(client):
    big = "id,client,task,owner,due_date,status\n" + "x" * (2 * 1024 * 1024)
    assert _upload(client, big).status_code == 413
