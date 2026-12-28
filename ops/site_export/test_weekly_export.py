"""Tests for the weekly export.  No network: Cloudflare's D1 is SQLite in memory with every migration in
migrations/ applied, and Kit is a stand-in that pages by cursor.  Run under `unshare -rn`:

    uv run --no-project --python 3.11.1 python -m unittest -v ops/site_export/test_weekly_export.py
"""

import csv
import datetime as dt
import io
import json
import os
import pathlib
import sqlite3
import stat
import sys
import tempfile
import unittest
import urllib.parse

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import weekly_export as wx  # noqa: E402

REPO = pathlib.Path(__file__).resolve().parents[2]
ACCOUNT = "0123456789abcdef0123456789abcdef"
DB = "11111111-2222-4333-8444-555555555555"
CF_TOKEN = "cf-token-value-for-tests"
KIT_KEY = "kit-key-value-for-tests"
DAY = dt.date(2026, 12, 21)


def migrated() -> sqlite3.Connection:
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    files = sorted((REPO / "migrations").glob("*.sql"))
    assert files, "no migrations found"
    for f in files:
        con.executescript(f.read_text(encoding="utf-8"))
    return con


def report(i, **kw):
    r = {"id": f"r{i:05d}", "received_at": f"2026-12-{10 + i % 10:02d}T0{i % 10}:00:00Z", "issue_type": "other",
         "comment": f"report {i}", "query": None, "trace_id": None, "context": "answer", "slack_status": "sent",
         "reply_email": None, "page_url": None, "page_view": None, "passage": None, "error_detail": None,
         "is_test": 0}
    r.update(kw)
    return r


class FakeD1:
    def __init__(self, rows=(), status=200):
        self.con = migrated()
        for r in rows:
            cols = list(r)
            self.con.execute(f"INSERT INTO feedback ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})",
                             [r[c] for c in cols])
        self.status = status
        self.calls = []
        self.after_count = None     # a function run after the first count, to change the table mid-export

    def __call__(self, method, url, headers, body):
        self.calls.append((method, url, headers, body))
        if self.status != 200:
            return self.status, b'{"success":false,"errors":[{"code":10000,"message":"SECRET reply text"}]}'
        sql = json.loads(body)["sql"]
        rows = [dict(r) for r in self.con.execute(sql).fetchall()]
        if sql.startswith("SELECT COUNT") and self.after_count:
            f, self.after_count = self.after_count, None
            f(self.con)
        return 200, json.dumps({"errors": [], "messages": [], "success": True,
                                "result": [{"meta": {"changes": 0}, "results": rows, "success": True}]}).encode()


def subscriber(i, state="active"):
    return {"id": 1000 + i, "first_name": f"Name{i}", "email_address": f"person{i}@example.org", "state": state,
            "created_at": "2026-12-20T10:00:00Z", "fields": {}, "attribution": {"referrer": "SECRET referrer"}}


class FakeKit:
    def __init__(self, subs, status=200):
        self.subs, self.status, self.calls = subs, status, []
        self.page_override = None

    def __call__(self, method, url, headers, body):
        self.calls.append((method, url, headers, body))
        if self.status != 200:
            return self.status, b'{"errors":["SECRET reply text"]}'
        q = dict(urllib.parse.parse_qsl(urllib.parse.urlparse(url).query))
        n = int(q["per_page"])
        start = int(q.get("after", "0"))
        page = self.subs[start:start + n]
        more = start + n < len(self.subs)
        pg = {"has_previous_page": start > 0, "has_next_page": more,
              "start_cursor": str(start), "end_cursor": str(start + len(page)), "per_page": n}
        if self.page_override:
            pg = self.page_override(pg)
        return 200, json.dumps({"subscribers": page, "pagination": pg}).encode()


class Both:
    """Routes a request to the fake Cloudflare or the fake Kit by its address."""
    def __init__(self, d1, kit):
        self.d1, self.kit = d1, kit

    def __call__(self, method, url, headers, body):
        if url.startswith(wx.CF_API + "/"):
            return self.d1(method, url, headers, body)
        if url.startswith(wx.KIT_API + "/"):
            return self.kit(method, url, headers, body)
        raise AssertionError("a request to an address that is neither Cloudflare's nor Kit's")


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = pathlib.Path(self.tmp.name) / "export"
        self.dir.mkdir(mode=0o700)
        os.chmod(self.dir, 0o700)
        self.env = {"GYA_EXPORT_DIR": str(self.dir), "CLOUDFLARE_API_TOKEN": CF_TOKEN,
                    "CLOUDFLARE_ACCOUNT_ID": ACCOUNT, "GYA_D1_DATABASE_ID": DB, "KIT_API_KEY": KIT_KEY}

    def tearDown(self):
        self.tmp.cleanup()

    def go(self, fetch, parts=("reports", "list"), env=None):
        out = io.StringIO()
        rc = wx.run(env if env is not None else self.env, list(parts), fetch=fetch, today=DAY, out=out)
        return rc, out.getvalue()

    def read_csv(self, name):
        with open(self.dir / name, newline="", encoding="utf-8") as f:
            return list(csv.DictReader(f))

    def files(self):
        return sorted(p.name for p in self.dir.iterdir())


class TestColumns(Base):
    def test_every_feedback_column_is_exported_but_is_test(self):
        cols = [r["name"] for r in migrated().execute("PRAGMA table_info(feedback)")]
        self.assertIn("is_test", cols, "the migrations must hold is_test for this test to mean anything")
        self.assertEqual(sorted(wx.REPORT_COLUMNS), sorted(c for c in cols if c not in wx.EXCLUDED_COLUMNS))
        self.assertEqual(list(wx.REPORT_COLUMNS), [c for c in cols if c != "is_test"], "in the table's order")

    def test_the_committed_database_id_is_read_from_wrangler(self):
        text = (REPO / "wrangler.jsonc").read_text(encoding="utf-8")
        got = wx.committed_database_id()
        self.assertIsNotNone(got)
        self.assertIn(f'"database_id": "{got}"', text)
        self.assertIsNone(wx.committed_database_id(pathlib.Path(self.tmp.name)))


class TestReports(Base):
    def test_real_reports_only_oldest_first_with_counts(self):
        rows = [report(i) for i in (5, 2, 7, 1, 6, 3, 4)] + [report(50, is_test=1, comment="TEST hello"),
                                                    report(51, is_test=1, comment="test 2")]
        d1 = FakeD1(rows)
        rc, out = self.go(d1, ["reports"])
        self.assertEqual(rc, 0, out)
        got = self.read_csv("feedback_reports_2026-12-21.csv")
        self.assertEqual(len(got), 7)
        self.assertNotEqual([r["id"] for r in rows[:7]], sorted(r["id"] for r in rows[:7]), "stored out of order")
        self.assertEqual(list(got[0]), list(wx.REPORT_COLUMNS))
        self.assertNotIn("TEST hello", [r["comment"] for r in got])
        want = sorted((r for r in rows if not r["is_test"]), key=lambda r: (r["received_at"], r["id"]))
        self.assertEqual([r["id"] for r in got], [r["id"] for r in want])
        self.assertEqual(out.strip(), 'weekly export: reports: wrote feedback_reports_2026-12-21.csv: '
                                      '{"reports": 7, "test_reports_left_out": 2}')

    def test_the_request_names_the_account_and_database_and_carries_the_token(self):
        d1 = FakeD1([report(1)])
        self.go(d1, ["reports"])
        for method, url, headers, body in d1.calls:
            self.assertEqual(method, "POST")
            self.assertEqual(url, f"https://api.cloudflare.com/client/v4/accounts/{ACCOUNT}/d1/database/{DB}/query")
            self.assertEqual(headers["Authorization"], f"Bearer {CF_TOKEN}")
            self.assertEqual(headers["Content-Type"], "application/json")
            self.assertEqual(list(json.loads(body)), ["sql"])

    def test_many_reports_come_in_pages_none_lost_none_twice(self):
        n = 2 * wx.PAGE_ROWS + 37
        d1 = FakeD1([report(i, received_at=f"2026-12-01T00:00:{i % 60:02d}Z") for i in range(n)])
        rc, out = self.go(d1, ["reports"])
        self.assertEqual(rc, 0, out)
        got = self.read_csv("feedback_reports_2026-12-21.csv")
        self.assertEqual(len(got), n)
        self.assertEqual(len({r["id"] for r in got}), n)
        selects = [json.loads(c[3])["sql"] for c in d1.calls if "LIMIT" in json.loads(c[3])["sql"]]
        self.assertEqual(len(selects), 3)

    def test_a_whole_page_exactly_asks_once_more_and_stops(self):
        d1 = FakeD1([report(i) for i in range(wx.PAGE_ROWS)])
        rc, out = self.go(d1, ["reports"])
        self.assertEqual(rc, 0, out)
        self.assertEqual(len(self.read_csv("feedback_reports_2026-12-21.csv")), wx.PAGE_ROWS)

    def test_text_survives_the_file_and_formulas_are_shown_as_text(self):
        rows = [report(1, comment='He said, "rest"\nand a second line; é', reply_email="a@example.org",
                       error_detail="upstream 502"),
                report(2, comment="=HYPERLINK(\"http://example.org\")"), report(3, comment="+1 agree"),
                report(4, comment="-minus"), report(5, comment="@at"), report(6, comment="\tTab"),
                report(7, comment="plain = not first")]
        self.go(FakeD1(rows), ["reports"])
        got = {r["id"]: r for r in self.read_csv("feedback_reports_2026-12-21.csv")}
        self.assertEqual(got["r00001"]["comment"], 'He said, "rest"\nand a second line; é')
        self.assertEqual(got["r00001"]["reply_email"], "a@example.org")
        self.assertEqual(got["r00001"]["query"], "")
        self.assertEqual(got["r00002"]["comment"], "'=HYPERLINK(\"http://example.org\")")
        self.assertEqual([got[f"r0000{i}"]["comment"] for i in (3, 4, 5, 6, 7)],
                         ["'+1 agree", "'-minus", "'@at", "'\tTab", "plain = not first"])

    def test_cloudflare_refusing_writes_nothing_and_says_so_without_its_text(self):
        rc, out = self.go(FakeD1([report(1)], status=403), ["reports"])
        self.assertEqual(rc, 1)
        self.assertEqual(out.strip(), "weekly export: reports: FAILED, nothing written: "
                                      "Cloudflare answered 403 instead of 200.")
        self.assertEqual(self.files(), [])

    def test_a_reply_that_is_not_a_successful_query_fails(self):
        bad = "the query did not succeed"
        for body, says in ((b"not json", "not with readable JSON"), (b"[]", "not with the expected shape"),
                           (b'{"success":false,"result":null}', bad),
                           (b'{"success":false,"result":[{"success":true,"results":[{"n":1}]}]}', bad),
                           (b'{"success":true,"result":[{"success":false,"results":[{"n":1}]}]}', bad),
                           (b'{"success":true,"result":[{"success":true,"results":{"n":1}}]}', bad),
                           (b'{"success":true,"result":[]}', bad),
                           (b'{"success":true,"result":[{"success":true,"results":[1]}]}', "not with rows")):
            rc, out = self.go(lambda *a, b=body: (200, b), ["reports"])
            self.assertEqual(rc, 1, body)
            self.assertEqual(out.strip(), "weekly export: reports: FAILED, nothing written: "
                                          f"Cloudflare answered 200, but {says}.", body)
            self.assertEqual(self.files(), [], body)

    def test_rows_with_other_columns_fail(self):
        d1 = FakeD1([report(1)])
        orig = d1.__call__

        def extra(method, url, headers, body):
            s, b = orig(method, url, headers, body)
            j = json.loads(b)
            for r in j["result"][0]["results"]:
                if "comment" in r:
                    r["is_test"] = 0
            return s, json.dumps(j).encode()
        rc, out = self.go(extra, ["reports"])
        self.assertEqual(rc, 1)
        self.assertIn("a row's columns are not the ones asked for", out)

    def test_fewer_reports_than_counted_fails(self):
        d1 = FakeD1([report(i) for i in range(5)])
        d1.after_count = lambda con: con.execute("DELETE FROM feedback WHERE id = 'r00002'")
        rc, out = self.go(d1, ["reports"])
        self.assertEqual(rc, 1)
        self.assertIn("4 reports came, fewer than the 5 counted first; run it again", out)
        self.assertEqual(self.files(), [])

    def test_a_report_arriving_during_the_export_is_kept(self):
        d1 = FakeD1([report(i) for i in range(5)])
        d1.after_count = lambda con: con.execute(
            "INSERT INTO feedback (id, received_at, issue_type, comment, context, slack_status) "
            "VALUES ('r99999', '2026-12-31T00:00:00Z', 'other', 'late', 'answer', 'sent')")
        rc, out = self.go(d1, ["reports"])
        self.assertEqual(rc, 0, out)
        self.assertEqual(len(self.read_csv("feedback_reports_2026-12-21.csv")), 6)

    def test_the_same_report_twice_fails(self):
        def dup(method, url, headers, body):
            sql = json.loads(body)["sql"]
            rows = [{"n": 1}] if sql.startswith("SELECT COUNT") else (
                [{c: report(1)[c] for c in wx.REPORT_COLUMNS}] * 2 if "OFFSET 0" in sql else [])
            return 200, json.dumps({"success": True, "result": [{"success": True, "results": rows}]}).encode()
        rc, out = self.go(dup, ["reports"])
        self.assertEqual(rc, 1)
        self.assertIn("the same report came twice", out)

    def test_a_count_that_is_not_a_number_fails(self):
        for n in ("5", None, -1, True, 2.5):
            def bad(method, url, headers, body, n=n):
                return 200, json.dumps({"success": True, "result": [{"success": True,
                                                                      "results": [{"n": n}]}]}).encode()
            rc, out = self.go(bad, ["reports"])
            self.assertEqual(rc, 1, n)
            self.assertIn("not with a count", out)


class TestList(Base):
    def test_every_subscriber_in_every_state_with_counts(self):
        subs = [subscriber(i) for i in range(5)] + [subscriber(5, "cancelled"), subscriber(6, "bounced")]
        kit = FakeKit(subs)
        rc, out = self.go(kit, ["list"])
        self.assertEqual(rc, 0, out)
        got = self.read_csv("email_list_2026-12-21.csv")
        self.assertEqual(list(got[0]), list(wx.SUBSCRIBER_COLUMNS))
        self.assertEqual([r["email_address"] for r in got], [s["email_address"] for s in subs])
        self.assertEqual(got[5]["state"], "cancelled")
        self.assertEqual(out.strip(), 'weekly export: list: wrote email_list_2026-12-21.csv: '
                                      '{"by_state": {"active": 5, "bounced": 1, "cancelled": 1}, "subscribers": 7}')
        self.assertNotIn("SECRET referrer", (self.dir / "email_list_2026-12-21.csv").read_text(encoding="utf-8"))

    def test_kit_is_asked_by_get_for_all_states_with_the_key_in_its_header(self):
        kit = FakeKit([subscriber(i) for i in range(3)])
        self.go(kit, ["list"])
        self.assertEqual(len(kit.calls), 1)
        method, url, headers, body = kit.calls[0]
        self.assertEqual((method, body), ("GET", None))
        u = urllib.parse.urlparse(url)
        self.assertEqual(f"{u.scheme}://{u.netloc}{u.path}", "https://api.kit.com/v4/subscribers")
        self.assertEqual(dict(urllib.parse.parse_qsl(u.query)), {"status": "all", "per_page": "1000"})
        self.assertEqual(headers["X-Kit-Api-Key"], KIT_KEY)
        self.assertNotIn(KIT_KEY, url)

    def test_pages_follow_the_end_cursor(self):
        n = 2 * wx.KIT_PER_PAGE + 5
        kit = FakeKit([subscriber(i) for i in range(n)])
        rc, out = self.go(kit, ["list"])
        self.assertEqual(rc, 0, out)
        self.assertEqual(len(self.read_csv("email_list_2026-12-21.csv")), n)
        afters = [dict(urllib.parse.parse_qsl(urllib.parse.urlparse(c[1]).query)).get("after") for c in kit.calls]
        self.assertEqual(afters, [None, str(wx.KIT_PER_PAGE), str(2 * wx.KIT_PER_PAGE)])

    def test_a_page_marker_that_cannot_be_read_fails(self):
        for change in (lambda pg: {**pg, "has_next_page": None}, lambda pg: {**pg, "has_next_page": True, "end_cursor": ""},
                       lambda pg: {**pg, "has_next_page": True, "end_cursor": None},
                       lambda pg: {k: v for k, v in pg.items() if k != "has_next_page"},
                       lambda pg: {**pg, "has_next_page": "false"}):
            kit = FakeKit([subscriber(i) for i in range(3)])
            kit.page_override = change
            rc, out = self.go(kit, ["list"])
            self.assertEqual(rc, 1)
            self.assertIn("its page marker could not be read", out)
            self.assertEqual(self.files(), [])

    def test_the_same_marker_twice_stops(self):
        kit = FakeKit([subscriber(i) for i in range(3)])
        kit.page_override = lambda pg: {**pg, "has_next_page": True, "end_cursor": "0"}
        rc, out = self.go(kit, ["list"])
        self.assertEqual(rc, 1)
        self.assertIn("the same page marker twice", out)
        self.assertEqual(len(kit.calls), 2)

    def test_kit_refusing_or_a_bad_shape_writes_nothing(self):
        rc, out = self.go(FakeKit([subscriber(1)], status=401), ["list"])
        self.assertEqual((rc, out.strip()), (1, "weekly export: list: FAILED, nothing written: "
                                                 "Kit answered 401 instead of 200."))
        for body in (b'{"subscribers":{}}', b'{"subscribers":[],"pagination":[]}',
                     b'{"subscribers":[{"id":1,"email_address":""}],"pagination":{"has_next_page":false}}'):
            rc, out = self.go(lambda *a, b=body: (200, b), ["list"])
            self.assertEqual(rc, 1, body)
        self.assertEqual(self.files(), [])

    def test_the_same_subscriber_twice_fails(self):
        kit = FakeKit([subscriber(1), subscriber(1)])
        rc, out = self.go(kit, ["list"])
        self.assertEqual(rc, 1)
        self.assertIn("the same subscriber came twice", out)


class TestRun(Base):
    def test_both_parts_by_default_from_main_settings(self):
        rc, out = self.go(Both(FakeD1([report(1)]), FakeKit([subscriber(1)])))
        self.assertEqual(rc, 0, out)
        self.assertEqual(self.files(), ["email_list_2026-12-21.csv", "feedback_reports_2026-12-21.csv"])
        for name in self.files():
            self.assertEqual(stat.S_IMODE(os.stat(self.dir / name).st_mode), 0o600, name)

    def test_one_part_failing_still_writes_the_other(self):
        rc, out = self.go(Both(FakeD1([report(1)], status=500), FakeKit([subscriber(1)])))
        self.assertEqual(rc, 1)
        self.assertEqual(self.files(), ["email_list_2026-12-21.csv"])
        self.assertIn("reports: FAILED", out)
        rc, out = self.go(Both(FakeD1([report(1)]), FakeKit([subscriber(1)], status=503)))
        self.assertEqual(rc, 1)
        self.assertIn("feedback_reports_2026-12-21.csv", self.files())

    def test_the_output_names_no_setting_value_no_report_text_and_no_address(self):
        rows = [report(1, comment="private words", reply_email="reply@example.org")]
        for fetch in (Both(FakeD1(rows), FakeKit([subscriber(1)])),
                      Both(FakeD1(rows, status=403), FakeKit([subscriber(1)], status=401))):
            rc, out = self.go(fetch)
            self.assertTrue(out)
            for s in (CF_TOKEN, KIT_KEY, ACCOUNT, DB, str(self.dir), "private words", "reply@example.org",
                      "person1@example.org", "SECRET"):
                self.assertNotIn(s, out, s)

    def test_a_failed_write_leaves_no_partial_file_and_an_earlier_file_untouched(self):
        old = self.dir / "feedback_reports_2026-12-14.csv"
        old.write_bytes(b"last week")
        today = self.dir / "feedback_reports_2026-12-21.csv"
        today.write_bytes(b"earlier run today")
        real = os.replace

        def broken(a, b):
            raise OSError(28, "No space left on device")
        os.replace = broken
        try:
            rc, out = self.go(FakeD1([report(1)]), ["reports"])
        finally:
            os.replace = real
        self.assertEqual(rc, 1)
        self.assertIn("FAILED, nothing written: the file could not be written (No space left on device).", out)
        self.assertEqual(self.files(), ["feedback_reports_2026-12-14.csv", "feedback_reports_2026-12-21.csv"])
        self.assertEqual(old.read_bytes(), b"last week")
        self.assertEqual(today.read_bytes(), b"earlier run today")

    def test_a_second_run_the_same_day_replaces_that_day_whole(self):
        self.go(FakeD1([report(1)]), ["reports"])
        self.go(FakeD1([report(1), report(2)]), ["reports"])
        self.assertEqual(len(self.read_csv("feedback_reports_2026-12-21.csv")), 2)
        self.assertEqual(self.files(), ["feedback_reports_2026-12-21.csv"])

    def test_a_network_failure_is_said_in_plain_words(self):
        with self.assertRaises(wx.Failed) as e:
            wx.http("GET", "http://127.0.0.1:9/", {})
        self.assertIn("could not be made", str(e.exception))


class TestSettings(Base):
    def nothing_ran(self, env, parts=("reports", "list"), says=""):
        calls = []
        rc, out = self.go(lambda *a: calls.append(a) or (500, b""), parts, env=env)
        self.assertEqual(rc, 2, out)
        self.assertEqual(calls, [], "nothing is asked before the settings are right")
        self.assertTrue(out.startswith("weekly export: nothing ran: "), out)
        self.assertIn(says, out)
        for s in (CF_TOKEN, KIT_KEY, ACCOUNT):
            self.assertNotIn(s, out)

    def test_the_folder_must_exist_be_a_folder_and_be_private(self):
        self.nothing_ran({**self.env, "GYA_EXPORT_DIR": ""}, says="GYA_EXPORT_DIR is not set")
        self.nothing_ran({**self.env, "GYA_EXPORT_DIR": str(self.dir / "none")}, says="does not exist")
        f = self.dir / "a_file"
        f.write_bytes(b"")
        self.nothing_ran({**self.env, "GYA_EXPORT_DIR": str(f)}, says="is not a folder")
        link = pathlib.Path(self.tmp.name) / "link"
        link.symlink_to(self.dir)
        self.nothing_ran({**self.env, "GYA_EXPORT_DIR": str(link)}, says="a link is refused")
        for mode in (0o750, 0o705, 0o701, 0o710):
            os.chmod(self.dir, mode)
            self.nothing_ran(self.env, says="open to group or others")
        os.chmod(self.dir, 0o700)
        rc, out = self.go(Both(FakeD1([]), FakeKit([])))
        self.assertEqual(rc, 0, "the same folder, closed again (700), is accepted: " + out)

    def test_each_part_needs_its_own_settings(self):
        self.nothing_ran({**self.env, "CLOUDFLARE_API_TOKEN": ""}, says="CLOUDFLARE_API_TOKEN is not set")
        self.nothing_ran({**self.env, "CLOUDFLARE_ACCOUNT_ID": ""}, says="CLOUDFLARE_ACCOUNT_ID")
        self.nothing_ran({**self.env, "CLOUDFLARE_ACCOUNT_ID": ACCOUNT + "0"}, says="CLOUDFLARE_ACCOUNT_ID")
        self.nothing_ran({**self.env, "GYA_D1_DATABASE_ID": "not-an-id"}, says="GYA_D1_DATABASE_ID")
        self.nothing_ran({**self.env, "KIT_API_KEY": ""}, says="KIT_API_KEY is not set")
        env = {k: v for k, v in self.env.items() if k != "KIT_API_KEY"}
        rc, out = self.go(FakeD1([report(1)]), ["reports"], env=env)
        self.assertEqual(rc, 0, "the reports alone need no Kit key")
        env = {k: v for k, v in self.env.items() if not k.startswith(("CLOUDFLARE", "GYA_D1"))}
        rc, out = self.go(FakeKit([subscriber(1)]), ["list"], env=env)
        self.assertEqual(rc, 0, "the list alone needs no Cloudflare setting")

    def test_the_database_defaults_to_the_committed_one(self):
        env = {k: v for k, v in self.env.items() if k != "GYA_D1_DATABASE_ID"}
        d1 = FakeD1([report(1)])
        rc, out = self.go(d1, ["reports"], env=env)
        self.assertEqual(rc, 0, out)
        self.assertIn(f"/d1/database/{wx.committed_database_id()}/query", d1.calls[0][1])

    def test_main_takes_only_known_parts(self):
        with self.assertRaises(SystemExit):
            wx.main(["--only", "everything"])


if __name__ == "__main__":
    unittest.main()
