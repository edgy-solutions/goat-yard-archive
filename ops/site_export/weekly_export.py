"""The weekly export of the site's reports and of the email list into a private folder on the server.

Chris, 2026-12-20, ruling aa6ac0c845a3531d, choice 2: "Yes to the weekly export of reports, into the same
private folder as the email-list export, which I will name. Build it after the form is live; I will place the
Cloudflare token myself."  Ruling 2d064f34faead810: the email list on Kit, "a weekly export to a private folder
on the server that I will name."  Ruling 7baf5528e656b9eb: test reports (is_test = 1) stay out of the export.

Run by Chris's scheduler, once a week, from a checkout of this repository:

    uv run --no-project --python 3.11.1 python ops/site_export/weekly_export.py

Standard library only.  Every setting comes from the environment, which Chris sets; nothing secret is in this
file or in the repository:

    GYA_EXPORT_DIR         the private folder Chris names.  It must already exist, be a folder (not a link),
                           belong to the user running this, and be closed to group and others (chmod 700).
    CLOUDFLARE_API_TOKEN   for the reports: a token with D1 Read on the account (Chris places it).
    CLOUDFLARE_ACCOUNT_ID  for the reports: the Cloudflare account the database belongs to.
    GYA_D1_DATABASE_ID     optional: the gya-feedback database id; by default the one committed in
                           wrangler.jsonc.
    KIT_API_KEY            for the email list: the Kit API key (the same key the Worker uses).

Each part is a full copy, not the week's changes, so a missed week loses nothing:

    feedback_reports_<date>.csv   every report with is_test = 0, oldest first, every column but is_test
    email_list_<date>.csv         every Kit subscriber with their state (active, cancelled, ...)

<date> is the day of the run in UTC.  A cell that a spreadsheet would take as a formula (it starts with
= + - @, a tab or a carriage return) is written with a leading ' so it shows as text.  A file is written whole or not at all (a temporary file in the same
folder, then renamed), readable by its owner only.  A part that fails writes nothing; the other part is still
written.  Earlier files are never changed or removed.  The output names counts only, never a report's text,
an address or a setting's value.

Exit status: 0 every part asked for was written; 1 a part failed; 2 the settings are wrong and nothing ran.
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import io
import json
import os
import pathlib
import re
import stat
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request

REPO = pathlib.Path(__file__).resolve().parents[2]
CF_API = "https://api.cloudflare.com/client/v4"
KIT_API = "https://api.kit.com/v4"
USER_AGENT = "goat-yard-archive weekly export"
TIMEOUT_S = 60
PAGE_ROWS = 1000           # D1 rows per query
KIT_PER_PAGE = 1000        # Kit's maximum (its documentation: "Default 500, maximum 1000")
MAX_PAGES = 1000           # a guard against a reply that never ends; 1,000,000 rows or subscribers

# The columns of the feedback table that are exported, in this order: every column the migrations create
# except is_test.  A test derives the full list from migrations/ and fails when a new column is not named here.
REPORT_COLUMNS = (
    "id", "received_at", "issue_type", "comment", "query", "trace_id", "context", "slack_status",
    "reply_email", "page_url", "page_view", "passage", "error_detail",
)
EXCLUDED_COLUMNS = ("is_test",)
SUBSCRIBER_COLUMNS = ("id", "email_address", "first_name", "state", "created_at")

UUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
ACCOUNT = re.compile(r"^[0-9a-f]{32}$")


class Failed(Exception):
    """A part could not be exported.  The message is plain words with no reply text and no setting value."""


class BadSettings(Exception):
    """The settings are wrong; nothing was run."""


# ---- HTTP ----

def http(method: str, url: str, headers: dict, body: bytes | None = None) -> tuple[int, bytes]:
    """One request.  Returns (status, body); a network failure raises Failed."""
    req = urllib.request.Request(url, data=body, method=method, headers={"User-Agent": USER_AGENT, **headers})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT_S) as res:
            return res.status, res.read()
    except urllib.error.HTTPError as e:
        return e.code, b""
    except (urllib.error.URLError, TimeoutError, OSError):
        raise Failed("the request could not be made (no connection or no answer within 60 seconds)")


def read_json(status: int, body: bytes, who: str) -> dict:
    if status != 200:
        raise Failed(f"{who} answered {status} instead of 200")
    try:
        j = json.loads(body)
    except (ValueError, UnicodeDecodeError):
        raise Failed(f"{who} answered 200, but not with readable JSON")
    if not isinstance(j, dict):
        raise Failed(f"{who} answered 200, but not with the expected shape")
    return j


# ---- The reports, from D1 ----

def committed_database_id(repo: pathlib.Path = REPO) -> str | None:
    """The gya-feedback database id committed in wrangler.jsonc, or None."""
    try:
        text = (repo / "wrangler.jsonc").read_text(encoding="utf-8")
    except OSError:
        return None
    m = re.search(r'"database_name"\s*:\s*"gya-feedback"\s*,\s*"database_id"\s*:\s*"([0-9a-f-]{36})"', text)
    return m.group(1) if m and UUID.match(m.group(1)) else None


def d1_query(fetch, settings: dict, sql: str) -> list[dict]:
    url = f"{CF_API}/accounts/{settings['account']}/d1/database/{settings['database']}/query"
    status, body = fetch("POST", url, {"Authorization": f"Bearer {settings['cf_token']}",
                                       "Content-Type": "application/json"},
                         json.dumps({"sql": sql}).encode())
    j = read_json(status, body, "Cloudflare")
    res = j.get("result")
    if j.get("success") is not True or not isinstance(res, list) or len(res) != 1 or not isinstance(res[0], dict) \
            or res[0].get("success") is not True or not isinstance(res[0].get("results"), list):
        raise Failed("Cloudflare answered 200, but the query did not succeed")
    rows = res[0]["results"]
    if not all(isinstance(r, dict) for r in rows):
        raise Failed("Cloudflare answered 200, but not with rows")
    return rows


def count(fetch, settings: dict, where: str) -> int:
    rows = d1_query(fetch, settings, f"SELECT COUNT(*) AS n FROM feedback WHERE {where}")
    n = rows[0].get("n") if len(rows) == 1 else None
    if not isinstance(n, int) or isinstance(n, bool) or n < 0:
        raise Failed("Cloudflare answered 200, but not with a count")
    return n


def export_reports(fetch, settings: dict) -> tuple[list[dict], dict]:
    """Every report with is_test = 0, oldest first.  Returns (rows, counts)."""
    real = count(fetch, settings, "is_test = 0")
    tests = count(fetch, settings, "is_test = 1")
    cols = ", ".join(REPORT_COLUMNS)
    rows: list[dict] = []
    for page in range(MAX_PAGES):
        got = d1_query(fetch, settings, f"SELECT {cols} FROM feedback WHERE is_test = 0 "
                                        f"ORDER BY received_at, id LIMIT {PAGE_ROWS} OFFSET {page * PAGE_ROWS}")
        for r in got:
            if set(r) != set(REPORT_COLUMNS):
                raise Failed("Cloudflare answered 200, but a row's columns are not the ones asked for")
        rows.extend(got)
        if len(got) < PAGE_ROWS:
            break
    else:
        raise Failed(f"more than {MAX_PAGES} pages of reports; stopped")
    ids = [r["id"] for r in rows]
    if len(set(ids)) != len(ids):
        raise Failed("the same report came twice (a report was removed while the export ran); run it again")
    if len(rows) < real:
        raise Failed(f"{len(rows)} reports came, fewer than the {real} counted first; run it again")
    return rows, {"reports": len(rows), "test_reports_left_out": tests}


# ---- The email list, from Kit ----

def export_list(fetch, settings: dict) -> tuple[list[dict], dict]:
    """Every subscriber, in every state.  Returns (rows, counts)."""
    rows: list[dict] = []
    after = None
    for _ in range(MAX_PAGES):
        q = {"status": "all", "per_page": str(KIT_PER_PAGE)}
        if after is not None:
            q["after"] = after
        status, body = fetch("GET", f"{KIT_API}/subscribers?{urllib.parse.urlencode(q)}",
                             {"X-Kit-Api-Key": settings["kit_key"], "Accept": "application/json"}, None)
        j = read_json(status, body, "Kit")
        subs, pg = j.get("subscribers"), j.get("pagination")
        if not isinstance(subs, list) or not isinstance(pg, dict) or not all(isinstance(s, dict) for s in subs):
            raise Failed("Kit answered 200, but not with the expected shape")
        for s in subs:
            if not isinstance(s.get("email_address"), str) or not s["email_address"]:
                raise Failed("Kit answered 200, but a subscriber has no email address")
            rows.append({c: s.get(c) for c in SUBSCRIBER_COLUMNS})
        if pg.get("has_next_page") is False:
            break
        if pg.get("has_next_page") is not True or not isinstance(pg.get("end_cursor"), str) or not pg["end_cursor"]:
            raise Failed("Kit answered 200, but its page marker could not be read")
        if pg["end_cursor"] == after:
            raise Failed("Kit gave the same page marker twice; stopped")
        after = pg["end_cursor"]
    else:
        raise Failed(f"more than {MAX_PAGES} pages of subscribers; stopped")
    ids = [r["id"] for r in rows]
    if len(set(map(str, ids))) != len(ids):
        raise Failed("the same subscriber came twice; run it again")
    states: dict = {}
    for r in rows:
        states[str(r["state"])] = states.get(str(r["state"]), 0) + 1
    return rows, {"subscribers": len(rows), "by_state": dict(sorted(states.items()))}


# ---- Writing ----

def check_folder(path: str) -> pathlib.Path:
    """The export folder: an existing folder, not a link, owned by this user, closed to group and others."""
    if not path:
        raise BadSettings("GYA_EXPORT_DIR is not set")
    p = pathlib.Path(path)
    try:
        st = os.lstat(p)
    except OSError:
        raise BadSettings("GYA_EXPORT_DIR does not exist; create it (chmod 700) first")
    if stat.S_ISLNK(st.st_mode) or not stat.S_ISDIR(st.st_mode):
        raise BadSettings("GYA_EXPORT_DIR is not a folder (a link is refused)")
    if st.st_uid != os.getuid():
        raise BadSettings("GYA_EXPORT_DIR belongs to another user")
    if st.st_mode & 0o077:
        raise BadSettings("GYA_EXPORT_DIR is open to group or others; chmod 700 it")
    return p


# A visitor's words go into these files.  A cell that starts with one of these is a formula to a spreadsheet,
# so it is written with a leading ' (shown as text).  The stored report and Kit's record are unchanged.
FORMULA_START = ("=", "+", "-", "@", "\t", "\r")


def cell(v) -> str:
    if v is None:
        return ""
    v = str(v)
    return "'" + v if v.startswith(FORMULA_START) else v


def to_csv(rows: list[dict], columns: tuple) -> bytes:
    buf = io.StringIO(newline="")
    w = csv.writer(buf, lineterminator="\r\n")
    w.writerow(columns)
    for r in rows:
        w.writerow([cell(r.get(c)) for c in columns])
    return buf.getvalue().encode("utf-8")


def write_whole(folder: pathlib.Path, name: str, data: bytes) -> pathlib.Path:
    """Write data to folder/name whole or not at all, readable by its owner only."""
    fd, tmp = tempfile.mkstemp(prefix=f".{name}.", suffix=".part", dir=folder)
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        dest = folder / name
        os.replace(tmp, dest)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    dfd = os.open(folder, os.O_RDONLY)
    try:
        os.fsync(dfd)
    finally:
        os.close(dfd)
    return dest


# ---- The run ----

def settings_from(env: dict, parts: list[str]) -> dict:
    s = {"folder": check_folder(env.get("GYA_EXPORT_DIR", ""))}
    if "reports" in parts:
        s["cf_token"] = env.get("CLOUDFLARE_API_TOKEN", "")
        s["account"] = env.get("CLOUDFLARE_ACCOUNT_ID", "")
        s["database"] = env.get("GYA_D1_DATABASE_ID", "") or committed_database_id() or ""
        if not s["cf_token"]:
            raise BadSettings("CLOUDFLARE_API_TOKEN is not set")
        if not ACCOUNT.match(s["account"]):
            raise BadSettings("CLOUDFLARE_ACCOUNT_ID is not set or is not a 32-character account id")
        if not UUID.match(s["database"]):
            raise BadSettings("GYA_D1_DATABASE_ID is not a database id, and none was found in wrangler.jsonc")
    if "list" in parts:
        s["kit_key"] = env.get("KIT_API_KEY", "")
        if not s["kit_key"]:
            raise BadSettings("KIT_API_KEY is not set")
    return s


def run(env: dict, parts: list[str], fetch=http, today: dt.date | None = None, out=sys.stdout) -> int:
    try:
        s = settings_from(env, parts)
    except BadSettings as e:
        print(f"weekly export: nothing ran: {e}.", file=out)
        return 2
    day = (today or dt.datetime.now(dt.timezone.utc).date()).isoformat()
    failed = False
    jobs = {
        "reports": (export_reports, f"feedback_reports_{day}.csv", REPORT_COLUMNS),
        "list": (export_list, f"email_list_{day}.csv", SUBSCRIBER_COLUMNS),
    }
    for part in parts:
        do, name, columns = jobs[part]
        try:
            rows, counts = do(fetch, s)
            write_whole(s["folder"], name, to_csv(rows, columns))
            print(f"weekly export: {part}: wrote {name}: {json.dumps(counts, sort_keys=True)}", file=out)
        except Failed as e:
            failed = True
            print(f"weekly export: {part}: FAILED, nothing written: {e}.", file=out)
        except OSError as e:
            failed = True
            print(f"weekly export: {part}: FAILED, nothing written: the file could not be written "
                  f"({e.strerror or 'error'}).", file=out)
    return 1 if failed else 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Weekly export of the site's reports and email list.")
    ap.add_argument("--only", choices=("reports", "list"), help="export one part only (default: both)")
    a = ap.parse_args(argv)
    return run(dict(os.environ), [a.only] if a.only else ["reports", "list"])


if __name__ == "__main__":
    sys.exit(main())
