"""One alert issue that keeps itself up to date: the worst problems first, grouped by cause, and
closed when nothing is wrong.

    uv run python -m equity.alarms                   # print the alert, change nothing
    uv run python -m equity.alarms --post            # write it to the GitHub issue

It reads two things:
  the scheduled jobs (config/alarms.yaml), from GitHub: a last run that was cancelled or failed,
      a schedule that has stopped, a run that is stuck, and a run that ended without doing its
      work. The last is counted from the run's own log, because a run can say "success" with
      nothing done: on 2026-12-26 one refreshed 2 of about 300 sources and passed.
  the newest day of source health (data/health/<day>.json, equity.health_history): refreshes that
      were refused, row counts that fell, fields that changed, and sources that do not answer.

The issue is edited in place. GitHub tells nobody about an edit, so a problem that was not there
at the last run is also written as one comment, which does send a notification. A problem that
stays is not commented on again. The keys of the known problems are kept in the issue's own text.

The repository is public. Only source ids, counts, dates and a cause from CAUSES are written: the
text of an error can quote a web address or a record, so it is never copied.
Deterministic: fixed rules, no scores.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import urllib.error
import urllib.request
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

from equity.config import _load
from equity.health_history import HISTORY, REFUSED_TRIES
from equity.lake_sync import OVERTAKEN, Store
from equity.site_lease import BUSY

TITLE = "Data alarms (this issue updates itself)"
MARK = "equity-alarms"
API = "https://api.github.com"
STALE_HEALTH = timedelta(hours=40)
MAX_BODY = 60_000  # GitHub refuses an issue body over 65,536 characters
SHOWN = 15  # sources listed per cause before the rest are only counted
MAX_LOG_JOBS = 60  # jobs of one run whose logs are read

# Heading of each group, in the order shown: what stops data coming in goes first.
GROUPS = {
    "job": "Scheduled jobs that did not do their work",
    "refused": "Refreshes that failed: the last good copy is kept, so it is getting old",
    "row_drop": "Row counts that fell more than 10%",
    "new_down": "Sources that stopped answering",
    "fields": "Sources whose fields changed",
    "old_down": "Sources down for more than a day, by cause",
    "not_checked": "Sources the nightly check had no time for",
}
QUIET = frozenset({"old_down", "not_checked"})  # listed, but never commented on

# What an error text means. The first match wins; the text itself is never shown.
CAUSES = (
    ("site asks for a CAPTCHA", re.compile(r"captcha|bot challenge", re.I)),
    ("robots.txt could not be read", re.compile(r"robots\.txt could not be read")),
    ("robots.txt does not allow it", re.compile(r"robots", re.I)),
    ("file must be downloaded by hand", re.compile(r"data/manual|FileNotFound|nothing delivered")),
    ("held for the owner's ruling", re.compile(r"^held")),
    ("site refuses us (HTTP 401 or 403)", re.compile(r"\b(status=|HTTP )40[13]\b")),
    ("page is gone (HTTP 404 or 410)", re.compile(r"\b(status=|HTTP )4(04|10)\b")),
    ("site error (HTTP 5xx)", re.compile(r"\b(status=|HTTP )5\d\d\b")),
    ("no connection or too slow",
     re.compile(r"Timeout|timed out|URLError|RemoteDisconnected|Connection|SSL|gaierror")),
    ("our check is broken", re.compile(r"KeyError|TypeError|AttributeError|NameError")),
    ("site answers with no rows",
     re.compile(r"no rows|\b0 (rows|total|judgment|parcels)|fields=\[\]|unexpected search")),
    ("page changed: the link or form was not found",
     re.compile(r"no link matching|SearchRefused|JSONDecodeError|LienConfigError")),
)  # fmt: skip
OTHER = "other"
DAY_FILE = re.compile(r"\d{4}-\d\d-\d\d\.json")


def cause_of(detail: str) -> str:
    return next((name for name, rx in CAUSES if rx.search(detail)), OTHER)


@dataclass(frozen=True)
class Problem:
    group: str
    key: str  # the same problem has the same key from one run to the next
    text: str
    size: float = 0.0  # bigger is worse, inside its group


@dataclass(frozen=True)
class Job:
    workflow: str
    name: str
    every_hours: float
    late_hours: float
    running_hours: float
    work: str = ""
    least: float = 0.0


def jobs(config_dir: Path | None = None) -> list[Job]:
    return [Job(**j) for j in _load("alarms.yaml", config_dir)["jobs"]]


# -- scheduled jobs ------------------------------------------------------------------------------

_STAMP = re.compile(r"^\S+Z ")


@dataclass
class Work:
    done: int = 0
    failed: int = 0
    unfinished: int = 0

    @property
    def total(self) -> int:
        return self.done + self.failed + self.unfinished


def _bare(word: str) -> str:
    """Without the mark of a warning, which GitHub's log writes as ##[warning]."""
    return word.removeprefix("##[warning]").removeprefix("::warning::")


def count_work(kind: str, log: str) -> Work:
    """What one job's log says it did. refresh: sources refreshed, and refused or not finished.
    build: `equity.lake run` prints "start <id>" and "done <id> rc=<n>"; a build cut off by the
    time limit prints no "done" and is resumed by the next run, so it is not a failure."""
    w = Work()
    started, refreshed = set[str](), set[str]()
    ended: dict[str, bool] = {}
    for raw in log.splitlines():
        line = _STAMP.sub("", raw)
        if kind == "refresh":
            if line.endswith((": refreshed", ": unchanged, carried")):
                w.done += 1
                refreshed.add(line.split(":")[0])
            elif "refresh not accepted" in line:
                w.unfinished += "build not finished" in line
                w.failed += "build not finished" not in line
            elif m := re.search(r"(\S+): skipped, another loader", line):
                w.failed += 1
                w.done -= _bare(m[1]) in refreshed  # until its upload was given up
        elif m := re.match(r"start (\S+) on ", line):
            started.add(m[1])
        elif m := re.match(r"done (\S+) rc=(-?\d+)", line):
            if m[2] == str(BUSY):  # another loader was reading its site: left for the next run
                started.discard(m[1])
            else:
                ended[m[1]] = m[2] == "0"
    if kind != "refresh":
        w.done = sum(ended.values())
        w.failed = len(ended) - w.done
        w.unfinished = len(started - set(ended))
    return w


def _when(iso: str) -> datetime:
    return datetime.fromisoformat(iso.replace("Z", "+00:00"))


def _hours(delta: timedelta) -> str:
    h = delta.total_seconds() / 3600
    return f"{h:.0f} hours" if h < 72 else f"{h / 24:.0f} days"


def job_problems(
    job: Job, runs: list[Mapping[str, Any]], now: datetime, work: Callable[[int], Work | None]
) -> list[Problem]:
    """`runs` are the workflow's scheduled runs, newest first. One problem at most: the first
    of late, stuck, cancelled, failed, did nothing that is true of the job."""

    def bad(what: str, text: str) -> list[Problem]:
        return [Problem("job", f"job:{job.workflow}:{what}", f"**{job.name}** {text}",
                        1000.0 / job.every_hours)]  # fmt: skip

    if not runs:
        return bad("late", "has no scheduled run on record.")
    newest = runs[0]
    age = now - _when(newest["run_started_at"])
    if age > timedelta(hours=job.late_hours):
        return bad("late", f"has not started for {_hours(age)}; it is due every "
                           f"{_hours(timedelta(hours=job.every_hours))}.")  # fmt: skip
    if newest["status"] != "completed" and age > timedelta(hours=job.running_hours):
        return bad("stuck", f"has been running for {_hours(age)} "
                            f"([run]({newest['html_url']})).")  # fmt: skip
    ended = [r for r in runs if r["status"] == "completed"]
    if not ended:
        return []
    last = ended[0]
    bad_in_a_row = next((i for i, r in enumerate(ended) if r["conclusion"] == "success"),
                        len(ended))  # fmt: skip
    link = f"[run of {last['run_started_at'][:16].replace('T', ' ')} UTC]({last['html_url']})"
    counted = work(int(last["id"])) if job.work else None
    tally = ""
    if counted and counted.total:
        tally = (f" It finished {counted.done:,} of {counted.total:,} sources "
                 f"({counted.failed:,} failed, {counted.unfinished:,} not finished).")  # fmt: skip
    if last["conclusion"] != "success":
        what = "cancelled" if last["conclusion"] == "cancelled" else "failed"
        verb = "was cancelled before it finished" if what == "cancelled" else "failed"
        again = f" That is {bad_in_a_row} in a row." if bad_in_a_row > 1 else ""
        return bad(what, f"{verb}: {link}.{again}{tally}")
    if counted and counted.total and job.work == "build" and counted.failed:
        ran = counted.done + counted.failed
        if counted.failed >= ran * (1 - job.least) or counted.failed >= 10:
            return bad("builds_failed", f"says success, but builds failed: {link}.{tally}")
    if (
        counted
        and job.work == "refresh"
        and counted.total
        and (counted.done < counted.total * job.least)
    ):
        return bad("little_done", f"says success but did little: {link}.{tally}")
    return []


# -- sources -------------------------------------------------------------------------------------


SKIPPED = "overtaken.json"  # beside the days of source health


def _numbers(detail: str) -> str:
    """The table and its two counts ("instrument: 104 -> 0 rows"), nothing else."""
    m = re.search(r"(?:([a-z_]+): )?([\d,]+) -> ([\d,]+) rows", detail)
    return "" if not m else (f"{m[1]}: " if m[1] else "") + f"{m[2]} to {m[3]} rows"


def _lost(numbers: str) -> float:
    n = [float(x.replace(",", "")) for x in re.findall(r"[\d,]+(?= (?:to|rows))", numbers)]
    return n[0] - n[1] if len(n) == 2 else 0.0


def source_problems(health: Mapping[str, Any], now: datetime) -> list[Problem]:
    """Problems of one day's health file (equity.health_history)."""
    out: list[Problem] = []
    day = date.fromisoformat(health["day"])
    midnight = datetime(day.year, day.month, day.day, tzinfo=UTC)
    if now - midnight > STALE_HEALTH + timedelta(hours=9):  # the check runs at about 09:00
        out.append(Problem("job", "health:stale", f"**Source health** was last recorded on {day}: "
                           "everything below about sources is that old.", 2000.0))  # fmt: skip
    for a in health.get("alerts") or []:
        sid, detail = a["source_id"], str(a["detail"])
        numbers = _numbers(detail)
        if a["alert"] == "refresh_refused":
            reason = detail.partition(":")[0]
            tries = re.search(r"\(try (\d+)", detail)
            n = int(tries[1]) if tries else 1
            tried = "1 try" if n == 1 else f"{n} tries"
            shown = f"{reason}{': ' + numbers if numbers else ''}, {tried}"
            out.append(Problem("refused", f"refused:{sid}", f"`{sid}`: {shown}", n))
        elif a["alert"] in ("row_drop", "refresh_drop"):
            text = f"`{sid}`: {numbers or 'fewer rows'}"
            out.append(Problem("row_drop", f"row_drop:{sid}", text, _lost(numbers)))
        elif a["alert"] == "fields_changed":
            m = re.search(r"added \[(.*?)\], removed \[(.*?)\]", detail)
            gone = m[2].count("'") // 2 if m else 0
            new = m[1].count("'") // 2 if m else 0
            text = f"`{sid}`: {gone} removed, {new} added"
            out.append(Problem("fields", f"fields:{sid}", text, gone * 1000 + new))
    went_down = {a["source_id"] for a in health.get("alerts") or [] if a["alert"] == "went_down"}
    skipped = 0
    for sid, s in sorted(health["sources"].items()):
        if s.get("not_checked"):
            skipped += 1
        if s["ok"]:
            continue
        since = str(s.get("down_since") or health["day"])
        cause = cause_of(str(s.get("detail") or ""))
        new = since == health["day"] if "down_since" in s else sid in went_down
        out.append(Problem("new_down" if new else "old_down", f"down:{sid}",
                           f"`{sid}`: {cause}" if new else f"{cause}|{sid}|{since}"))  # fmt: skip
    if skipped:
        out.append(Problem("not_checked", "not_checked", f"{skipped:,} sources", skipped))
    return out


# -- the issue -----------------------------------------------------------------------------------


def _worst_first(problems: Iterable[Problem]) -> list[Problem]:
    order = {g: i for i, g in enumerate(GROUPS)}
    return sorted(problems, key=lambda p: (order[p.group], -p.size, p.key))


def _by_cause(problems: list[Problem]) -> list[str]:
    causes: dict[str, list[tuple[str, str]]] = {}
    for p in problems:
        cause, sid, since = p.text.split("|")
        causes.setdefault(cause, []).append((sid, since))
    lines = []
    for cause, found in sorted(causes.items(), key=lambda kv: (-len(kv[1]), kv[0])):
        names = " ".join(f"`{sid}`" for sid, _ in sorted(found))
        oldest = min(since for _, since in found)
        lines.append(f"<details><summary>{len(found):,}: {cause} (oldest since {oldest})"
                     f"</summary>\n\n{names}\n\n</details>")  # fmt: skip
    return lines


def render(problems: list[Problem], now: datetime) -> str:
    """The issue's text. Ends with the keys of every problem in it, for the next run."""
    found = _worst_first(problems)
    stamp = now.astimezone(UTC).strftime("%Y-%m-%d %H:%M UTC")
    lines = [f"Checked {stamp}. **{len(found):,} open.** Worst first. This text is replaced on "
             "every check; a comment is added only for a new problem. What to do about each one: "
             "`docs/ops/runbook.md`.", ""]  # fmt: skip
    for group, heading in GROUPS.items():
        mine = [p for p in found if p.group == group]
        if not mine:
            continue
        lines.append(f"## {heading} ({len(mine):,})")
        if group == "old_down":
            lines += _by_cause(mine)
        else:
            lines += [f"- {p.text}" for p in mine[:SHOWN]]
            if len(mine) > SHOWN:
                lines.append(f"- and {len(mine) - SHOWN:,} more")
        lines.append("")
    keys = json.dumps(sorted(p.key for p in found if p.group not in QUIET), separators=(",", ":"))
    tail = f"<!-- {MARK} {keys} -->"
    text = "\n".join(lines)
    room = MAX_BODY - len(tail) - 40
    if len(text) > room:
        text = text[:room].rsplit("\n", 1)[0] + "\n\n(cut short)\n"
    return f"{text}\n{tail}\n"


def known_keys(body: str) -> set[str]:
    m = re.search(rf"<!-- {MARK} (\[.*?\]) -->", body or "", re.S)
    try:
        return set(json.loads(m[1])) if m else set()
    except ValueError:
        return set()


def news(problems: list[Problem], known: set[str]) -> str:
    """The comment for problems that were not there last time; empty when there are none."""
    new = [p for p in _worst_first(problems) if p.group not in QUIET and p.key not in known]
    if not new:
        return ""
    lines = [f"**{len(new):,} new.**", ""]
    for group, heading in GROUPS.items():
        mine = [p for p in new if p.group == group]
        if mine:
            lines += [f"{heading}:", *(f"- {p.text}" for p in mine[:SHOWN])]
            if len(mine) > SHOWN:
                lines.append(f"- and {len(mine) - SHOWN:,} more")
            lines.append("")
    return "\n".join(lines)


@dataclass
class GitHub:
    repo: str
    token: str
    api: str = API
    calls: list[str] = field(default_factory=list)

    def send(self, method: str, path: str, body: Mapping[str, Any] | None = None) -> bytes:
        req = urllib.request.Request(  # noqa: S310
            f"{self.api}/repos/{self.repo}/{path}", method=method,
            data=json.dumps(body).encode() if body is not None else None,
            headers={"Accept": "application/vnd.github+json", "User-Agent": "equity-alarms",
                     "Content-Type": "application/json"})  # fmt: skip
        if self.token:  # not forwarded when GitHub redirects a log to its file store
            req.add_unredirected_header("Authorization", f"Bearer {self.token}")
        self.calls.append(f"{method} {path}")
        with urllib.request.urlopen(req, timeout=60) as resp:  # noqa: S310
            return bytes(resp.read())

    def json(self, method: str, path: str, body: Mapping[str, Any] | None = None) -> Any:
        return json.loads(self.send(method, path, body) or b"null")


def run_work(gh: GitHub, kind: str, run_id: int) -> Work | None:
    """The work counted over every job log of a run. None when no log can be read."""
    total, read = Work(), 0
    listed = gh.json("GET", f"actions/runs/{run_id}/jobs?per_page=100")["jobs"]
    for job in listed[:MAX_LOG_JOBS]:
        try:
            log = gh.send("GET", f"actions/jobs/{job['id']}/logs").decode("utf-8", "replace")
        except (urllib.error.URLError, TimeoutError):  # an expired or missing log
            continue
        read += 1
        w = count_work(kind, log)
        total.done += w.done
        total.failed += w.failed
        total.unfinished += w.unfinished
    return total if read else None


def fetch_latest(store: Store, history: Path) -> str:
    """Download the newest day of the stored health history (one file of about 1 MB, not the
    whole history). Storage that cannot be read leaves no file: collect() then reports that."""
    try:
        files, folders = store.list_dir("health/")
        days = [n for n in files if DAY_FILE.fullmatch(n)]
        if not days:
            return "no health record in storage"
        newest = max(days)
        history.mkdir(parents=True, exist_ok=True)
        (history / newest).write_bytes(store.download(f"health/{newest}"))
        noted = store.list_dir(OVERTAKEN)[0] if "overtaken" in folders else {}
        skipped = {n.removesuffix(".json"): json.loads(store.download(OVERTAKEN + n))
                   for n in noted}  # fmt: skip
        (history / SKIPPED).write_text(json.dumps(skipped, sort_keys=True))
    except OSError as exc:
        return f"health record not read: {type(exc).__name__}"
    return f"health record of {newest.removesuffix('.json')}"


def collect(gh: GitHub, history: Path, now: datetime, job_list: list[Job]) -> list[Problem]:
    out: list[Problem] = []
    for job in job_list:
        path = f"actions/workflows/{job.workflow}/runs?event=schedule&per_page=20"
        runs = gh.json("GET", path)["workflow_runs"]
        out += job_problems(job, runs, now, lambda i, k=job.work: run_work(gh, k, i))  # type: ignore[misc]
    days = sorted(p for p in history.glob("*.json") if DAY_FILE.fullmatch(p.name))
    if days:
        out += source_problems(json.loads(days[-1].read_text()), now)
    else:
        text = "**Source health** has no record to read."
        out.append(Problem("job", "health:none", text, 2000.0))
    if (history / SKIPPED).exists():
        out += overtaken_problems(json.loads((history / SKIPPED).read_text()))
    return out


def overtaken_problems(skipped: Mapping[str, Mapping[str, Any]]) -> list[Problem]:
    """Sources whose last refreshes were all skipped (lake_sync.count_overtaken)."""
    return [Problem("refused", f"overtaken:{sid}",
                    f"`{sid}`: skipped {s['times']} times running since {s['since']}, another "
                    "loader stored more of it each time", s["times"])
            for sid, s in sorted(skipped.items()) if s["times"] >= REFUSED_TRIES]  # fmt: skip


def find_issue(gh: GitHub) -> Mapping[str, Any] | None:
    """The alert issue, open or closed: the newest a workflow opened with our title and our mark
    in its text. The repository is public: an issue a person opens as a copy is never edited."""
    for page in range(1, 11):
        path = f"issues?state=all&per_page=100&page={page}&sort=created&direction=desc"
        found = gh.json("GET", path)
        for i in found:
            if (
                i["title"] == TITLE
                and "pull_request" not in i
                and (i.get("user") or {}).get("type") == "Bot"
                and f"<!-- {MARK} " in (i.get("body") or "")
            ):
                return dict(i)
        if len(found) < 100:
            return None
    return None


def post(gh: GitHub, problems: list[Problem], now: datetime) -> str:
    """Create, edit, reopen or close the alert issue. Returns what was done."""
    issue = find_issue(gh)
    body = render(problems, now)
    if issue is None:
        if not problems:
            return "nothing wrong, no issue"
        made = gh.json("POST", "issues", {"title": TITLE, "body": body})
        return f"opened #{made['number']}"
    n = issue["number"]
    was_open = issue["state"] == "open"
    if not problems:
        if was_open:
            gh.json("PATCH", f"issues/{n}", {"body": body, "state": "closed"})
            gh.json("POST", f"issues/{n}/comments", {"body": "All clear. Closed until something "
                                                             "breaks."})  # fmt: skip
            return f"closed #{n}"
        return f"nothing wrong, #{n} stays closed"
    comment = news(problems, known_keys(issue.get("body") or "") if was_open else set())
    gh.json("PATCH", f"issues/{n}", {"body": body, "state": "open"})
    if comment:
        gh.json("POST", f"issues/{n}/comments", {"body": comment})
    done = "updated" if was_open else "reopened"
    return f"{done} #{n}" + (", new problems commented" if comment else "")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="equity.alarms")
    ap.add_argument("--repo", default=os.environ.get("GITHUB_REPOSITORY", "brandonoscar/equity"))
    ap.add_argument("--history", type=Path, default=HISTORY)
    ap.add_argument("--now", type=datetime.fromisoformat, default=None)
    ap.add_argument("--fetch", action="store_true",
                    help="first download the newest health record from object storage")  # fmt: skip
    ap.add_argument("--post", action="store_true", help="write the issue (default: print it)")
    args = ap.parse_args(argv)
    now = args.now or datetime.now(UTC)
    if now.tzinfo is None:
        now = now.replace(tzinfo=UTC)
    gh = GitHub(args.repo, os.environ.get("GH_TOKEN", ""), os.environ.get("GITHUB_API_URL", API))
    if args.fetch:
        print(fetch_latest(Store(log=lambda _m: None), args.history))
    problems = collect(gh, args.history, now, jobs())
    if args.post:
        print(post(gh, problems, now))
    else:
        print(render(problems, now))
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
