"""equity.alarms: one alert issue that updates itself. Offline; every id is made up."""

from __future__ import annotations

import json
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from equity import alarms
from equity.alarms import Job, Problem, Work

NOW = datetime(2026, 12, 27, 21, tzinfo=UTC)
NIGHTLY = Job("nightly.yml", "Nightly source check", 24, 30, 4)
REFRESH = Job("refresh.yml", "Refresh", 6, 10, 3, "refresh", 0.5)
LOADER = Job("lake.yml", "Loader", 6, 10, 7, "build", 0.5)


def _run(hours_ago: float, conclusion: str | None = "success", n: int = 1) -> dict[str, Any]:
    at = NOW - timedelta(hours=hours_ago)
    return {"id": n, "html_url": f"https://example.org/runs/{n}", "conclusion": conclusion,
            "status": "completed" if conclusion else "in_progress",
            "run_started_at": at.strftime("%Y-%m-%dT%H:%M:%SZ")}  # fmt: skip


def _none(_run_id: int) -> Work | None:
    return None


@pytest.mark.parametrize(
    ("job", "runs", "work", "key", "says"),
    [
        (NIGHTLY, [], None, "late", "no scheduled run"),
        (NIGHTLY, [_run(80)], None, "late", "has not started for 3 days"),
        (NIGHTLY, [_run(5, None)], None, "stuck", "running for 5 hours"),
        (NIGHTLY, [_run(12, "cancelled")], None, "cancelled", "was cancelled before it finished"),
        (NIGHTLY, [_run(12, "failure"), _run(36, "cancelled")], None, "failed", "2 in a row"),
        (NIGHTLY, [_run(12, "failure"), _run(36)], None, "failed", "failed"),
        # it says success, but refreshed 2 of 299 (2026-12-26 00:52)
        (REFRESH, [_run(2)], Work(2, 8, 289), "little_done", "finished 2 of 299 sources"),
        (LOADER, [_run(8)], Work(4, 26, 5), "builds_failed", "finished 4 of 35 sources"),
    ],
)
def test_a_job_that_did_not_do_its_work_is_one_problem(
    job: Job, runs: list[Mapping[str, Any]], work: Work | None, key: str, says: str
) -> None:
    (p,) = alarms.job_problems(job, runs, NOW, lambda _i: work)
    assert p.key == f"job:{job.workflow}:{key}" and says in p.text


@pytest.mark.parametrize(
    ("job", "runs", "work"),
    [
        (NIGHTLY, [_run(12)], None),
        (NIGHTLY, [_run(1, None)], None),  # its first run, still going
        (NIGHTLY, [_run(1, None), _run(25)], None),
        (REFRESH, [_run(2)], Work(107, 0, 8)),
        (REFRESH, [_run(2)], None),  # no log could be read
        (REFRESH, [_run(2)], Work()),  # nothing was due
        (LOADER, [_run(8)], Work(30, 1, 9)),  # what is not finished resumes next run
    ],
)
def test_a_job_that_worked_is_no_problem(
    job: Job, runs: list[Mapping[str, Any]], work: Work | None
) -> None:
    assert alarms.job_problems(job, runs, NOW, lambda _i: work) == []


def test_work_is_counted_from_the_log() -> None:
    log = "\n".join(f"2026-12-27T14:11:16.1234567Z {x}" for x in (
        "aa.one.liens: refreshed", "aa.two.liens: unchanged, carried",
        "##[warning]aa.three.liens: refresh not accepted, last good build kept: "
        "build not finished: 0 of 18 parts built (try 4)",
        "##[warning]aa.four.liens: refresh not accepted, last good build kept: "
        "empty: instrument: 104 -> 0 rows (try 2)",
        "start aa.one.liens on example.org (free 86.3 GB)", "done aa.one.liens rc=0",
        "start aa.two.liens on example.org (free 86.3 GB)", "done aa.two.liens rc=1",
        "start aa.three.liens on example.org (free 86.3 GB)"))  # fmt: skip
    assert alarms.count_work("refresh", log) == Work(done=2, failed=1, unfinished=1)
    assert alarms.count_work("build", log) == Work(done=1, failed=1, unfinished=1)


@pytest.mark.parametrize(
    ("detail", "cause"),
    [
        ("KeyError('portal')", "our check is broken"),
        ("AccessDenied('robots.txt disallows https://example.org/x')",
         "robots.txt does not allow it"),
        ("AccessDenied('robots.txt could not be read, so not asked for https://example.org/x')",
         "robots.txt could not be read"),
        ("status=200 fields=[]", "site answers with no rows"),
        ("status=403 listed=False", "site refuses us (HTTP 401 or 403)"),
        ("RuntimeError('zz.a.b: HTTP 404 from https://example.org')",
         "page is gone (HTTP 404 or 410)"),
        ("SocrataError('HTTP 503 from https://example.org')", "site error (HTTP 5xx)"),
        ("TimeoutError('The read operation timed out')", "no connection or too slow"),
        ("CaptchaRequired('the page requires a CAPTCHA')", "site asks for a CAPTCHA"),
        ("LienConfigError(\"zz.a.b: no link matching 'x'\")",
         "page changed: the link or form was not found"),
        ("FileNotFoundError('data/manual/zz/x.zip')", "file must be downloaded by hand"),
        ("something new", "other"),
    ],
)  # fmt: skip
def test_error_texts_are_grouped_by_cause(detail: str, cause: str) -> None:
    assert alarms.cause_of(detail) == cause


def _health(day: str = "2026-12-27") -> dict[str, Any]:
    ok = {"ok": True, "detail": "ok"}
    return {"day": day, "alerts": [
        {"source_id": "aa.x.sales", "alert": "refresh_refused",
         "detail": "empty: instrument: 1,104 -> 0 rows (try 3, 2026-12-27)"},
        {"source_id": "aa.y.sales", "alert": "refresh_refused",
         "detail": "build not finished: 0 of 4 parts built (try 1, 2026-12-27)"},
        {"source_id": "aa.z.sales", "alert": "row_drop", "detail": "772,589 -> 0 rows"},
        {"source_id": "aa.w.sales", "alert": "refresh_drop", "detail": "party: 90 -> 60 rows"},
        {"source_id": "aa.v.sales", "alert": "fields_changed",
         "detail": "added ['c'], removed ['a', 'b']"},
        {"source_id": "aa.new", "alert": "went_down", "detail": "HTTP 503"},
    ], "sources": {
        "aa.fine": ok, "aa.skipped": {**ok, "not_checked": True},
        "aa.new": {"ok": False, "detail": "HTTP 503 https://example.org/?q=TESTOWNER+ALPHA",
                   "down_since": day},
        "aa.old": {"ok": False, "detail": "KeyError('portal')", "down_since": "2026-12-01"},
        "aa.legacy": {"ok": False, "detail": "KeyError('portal')"},  # before down_since was kept
    }}  # fmt: skip


def test_source_problems_and_the_text_of_the_issue() -> None:
    found = alarms.source_problems(_health(), NOW)
    text = alarms.render(found, NOW)
    order = [text.index(h) for g, h in alarms.GROUPS.items() if g != "job"]
    assert order == sorted(order)
    assert "`aa.x.sales`: empty: instrument: 1,104 to 0 rows, 3 tries" in text
    assert "`aa.y.sales`: build not finished, 1 try" in text
    assert text.index("aa.z.sales") < text.index("aa.w.sales")  # the bigger fall first
    assert "`aa.v.sales`: 2 removed, 1 added" in text
    assert "`aa.new`: site error (HTTP 5xx)" in text
    assert "2: our check is broken (oldest since 2026-12-01)" in text
    assert "TESTOWNER" not in text and "example.org" not in text  # never the error's own text
    keys = alarms.known_keys(text)
    assert "down:aa.new" in keys and "down:aa.old" not in keys
    assert alarms.news(found, keys) == ""
    assert "**1 new.**" in alarms.news(found, keys - {"down:aa.new"})


def test_an_old_health_file_is_itself_a_problem() -> None:
    found = alarms.source_problems(_health("2026-12-25"), NOW)
    assert found[0].key == "health:stale"


def test_a_long_issue_is_cut_but_keeps_its_keys() -> None:
    many = [Problem("old_down", f"down:aa.{i:05d}", f"other|aa.{'x' * 40}.{i:05d}|2026-12-01")
            for i in range(3000)] + [Problem("job", "job:a:late", "late")]  # fmt: skip
    text = alarms.render(many, NOW)
    assert len(text) <= alarms.MAX_BODY and "(cut short)" in text
    assert alarms.known_keys(text) == {"job:a:late"}
    fifty = [Problem("new_down", f"down:aa.{i}", f"`aa.{i}`: other") for i in range(50)]
    assert "- and 35 more" in alarms.render(fifty, NOW)
    assert "- and 35 more" in alarms.news(fifty, set())
    assert alarms.known_keys("<!-- equity-alarms [bad] -->") == set()


class Hub(alarms.GitHub):
    """A GitHub that keeps issues in memory."""

    def __init__(self) -> None:
        super().__init__("o/r", "t")
        self.issues: list[dict[str, Any]] = [
            {
                "number": 1,
                "title": alarms.TITLE,
                "state": "open",
                "body": "<!-- equity-alarms [] -->",
                "user": {"type": "User"},
            }
        ]
        self.comments: list[str] = []
        self.runs: dict[str, list[dict[str, Any]]] = {}
        self.logs: dict[str, str] = {}

    def send(self, method: str, path: str, body: Mapping[str, Any] | None = None) -> bytes:
        self.calls.append(f"{method} {path}")
        if path.startswith("actions/workflows/"):
            return json.dumps({"workflow_runs": self.runs.get(path.split("/")[2], [])}).encode()
        if path.endswith("/jobs?per_page=100"):
            return json.dumps({"jobs": [{"id": k} for k in self.logs]}).encode()
        if path.endswith("/logs"):
            text = self.logs[path.split("/")[2]]
            if not text:
                raise TimeoutError("log gone")
            return text.encode()
        if method == "GET":
            return json.dumps(self.issues[::-1]).encode()
        assert body is not None
        if path == "issues":
            self.issues.append(
                {"number": len(self.issues) + 1, "state": "open", "user": {"type": "Bot"}, **body}
            )
            return json.dumps(self.issues[-1]).encode()
        if path.endswith("/comments"):
            self.comments.append(str(body["body"]))
        else:
            self.issues[int(path.split("/")[1]) - 1].update(body)
        return b"{}"


def test_one_issue_is_opened_edited_closed_and_reopened() -> None:
    hub = Hub()
    a = Problem("job", "job:n:cancelled", "**Nightly** was cancelled")
    b = Problem("new_down", "down:aa.b", "`aa.b`: other")
    assert alarms.post(hub, [], NOW) == "nothing wrong, no issue"
    assert alarms.post(hub, [a], NOW) == "opened #2"
    assert alarms.post(hub, [a], NOW) == "updated #2" and hub.comments == []  # known: no comment
    assert alarms.post(hub, [a, b], NOW) == "updated #2, new problems commented"
    assert len(hub.comments) == 1 and "aa.b" in hub.comments[0]
    assert "cancelled" not in hub.comments[0]
    assert alarms.post(hub, [], NOW) == "closed #2" and hub.issues[1]["state"] == "closed"
    assert alarms.post(hub, [], NOW) == "nothing wrong, #2 stays closed"
    assert alarms.post(hub, [a], NOW) == "reopened #2, new problems commented"
    assert (
        len(hub.issues) == 2 and hub.issues[0]["body"] == "<!-- equity-alarms [] -->"
    )  # never touched


def test_a_cancelled_job_and_a_failed_source_each_raise_one_alert(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    hub = Hub()
    soon = {j.workflow: [_run(1)] for j in alarms.jobs()}
    hub.runs = {**soon, "nightly.yml": [_run(12, "cancelled")]}
    hub.logs = {"7": "2026-12-27T14:00:00Z aa.one: refreshed\n"
                     "2026-12-27T14:00:00Z done aa.one rc=0", "8": ""}  # fmt: skip
    down = {"ok": False, "detail": "HTTP 503", "down_since": "2026-12-27"}
    day = {"day": "2026-12-27", "alerts": [], "sources": {"aa.down": down}}
    (tmp_path / "2026-12-27.json").write_text(json.dumps(day))
    monkeypatch.setattr(alarms, "GitHub", lambda *_a: hub)
    args = ["--history", str(tmp_path), "--now", "2026-12-27T21:00:00"]
    assert alarms.main(args) == 0
    assert "2 open" in capsys.readouterr().out and len(hub.issues) == 1  # printed, not posted
    assert alarms.main([*args, "--post"]) == 0 and alarms.main([*args, "--post"]) == 0
    assert len(hub.issues) == 2 and hub.comments == []
    assert alarms.known_keys(hub.issues[1]["body"]) == {"job:nightly.yml:cancelled",
                                                        "down:aa.down"}  # fmt: skip


def test_no_health_record_is_a_problem_and_unreadable_logs_count_as_unknown(
    tmp_path: Path,
) -> None:
    hub = Hub()
    hub.logs = {"8": ""}
    assert [p.key for p in alarms.collect(hub, tmp_path, NOW, [])] == ["health:none"]
    assert alarms.run_work(hub, "build", 1) is None
    assert alarms.find_issue(hub) is None


def test_the_token_is_not_sent_on_when_a_log_redirects(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[Any] = []

    class Resp:
        def __enter__(self) -> Resp:
            return self

        def __exit__(self, *_a: object) -> None:
            return None

        def read(self) -> bytes:
            return b'{"ok": 1}'

    def opened(req: Any, timeout: float) -> Resp:
        seen.append(req)
        return Resp()

    monkeypatch.setattr(alarms.urllib.request, "urlopen", opened)
    assert alarms.GitHub("o/r", "test-token").json("POST", "issues", {"a": 1}) == {"ok": 1}
    req = seen[0]
    assert req.full_url == "https://api.github.com/repos/o/r/issues" and req.data == b'{"a": 1}'
    assert "Authorization" in req.unredirected_hdrs and "Authorization" not in req.headers


def test_only_the_newest_health_record_is_downloaded(tmp_path: Path) -> None:
    got: list[str] = []

    class Fake:
        names: tuple[str, ...] = ("2026-12-26.json", "2026-12-27.json", "rechecks.json")

        def list_dir(self, prefix: str) -> tuple[list[str], list[str]]:
            return [n for n in self.names], ["rechecks"]

        def download(self, key: str) -> bytes:
            got.append(key)
            return b"{}"

    fake: Any = Fake()
    assert alarms.fetch_latest(fake, tmp_path) == "health record of 2026-12-27"
    assert got == ["health/2026-12-27.json"] and (tmp_path / "2026-12-27.json").exists()
    fake.names = ()
    assert alarms.fetch_latest(fake, tmp_path) == "no health record in storage"

    def broken(_p: str) -> None:
        raise ConnectionError("https://example.org/secret-path")

    fake.list_dir = broken
    assert alarms.fetch_latest(fake, tmp_path) == "health record not read: ConnectionError"
