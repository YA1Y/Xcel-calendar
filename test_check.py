"""Scenario tests for check.py and build.py. Run: python3 -m unittest test_check"""
import hashlib, json, pathlib, runpy, shutil, subprocess, sys, tempfile, unittest, urllib.error, urllib.request
import check

U = "https://swimxcel.org/wp-content/uploads/"
PLACEHOLDER = "data:image/svg+xml,%3Csvg%3E%3C/svg%3E"

def page(*calendar_urls, main=True):
    """A page shaped like the real one: logo/menu images outside <main>, lazy-loaded calendars inside."""
    imgs = "".join(f'<img decoding="async" src="{PLACEHOLDER}" data-orig-src="{u}" alt="" width="969">'
                   for u in calendar_urls)
    body = f"<h2>Summer Calendar Example:</h2>{imgs}"
    header = f'<img src="{U}2023/02/XCEL-Logo-0209.png"><img src="{U}2025/06/Team-Photo-Oct2025.jpg">'
    return f"<html>{header}" + (f'<main id="main">{body}</main>' if main else body) + "</html>"

def sha(b):
    return hashlib.sha256(b).hexdigest()

FILES = {U + "2026/09/Oct2026v2.jpg": b"oct", U + "2026/10/Nov26v1.jpg": b"nov"}

def data(**extra):
    d = {"source_images": {
        "2026-10": {"url": U + "2026/09/Oct2026v2.jpg", "sha256": sha(b"oct")},
        "2026-11": {"url": U + "2026/10/Nov26v1.jpg", "sha256": sha(b"nov")}}}
    d.update(extra)
    return d

class CheckTest(unittest.TestCase):
    def run_check(self, html, d=None, files=None):
        files = {**FILES, **(files or {})}
        with tempfile.TemporaryDirectory() as out:
            lines, code = check.check(html, d or data(), files.__getitem__, pathlib.Path(out), 2026)
        return {(l.split()[0], l.split()[1]) for l in lines}, code

    def test_current_page_needs_nothing(self):
        got, code = self.run_check(page(U + "2026/09/Oct2026v2.jpg", U + "2026/10/Nov26v1.jpg"))
        self.assertEqual(got, {("UNCHANGED", "2026-10"), ("UNCHANGED", "2026-11")})
        self.assertEqual(code, 0)

    def test_monthly_turnover_old_gone_new_added(self):
        dec = U + "2026/11/Dec26v1.jpg"
        got, code = self.run_check(page(U + "2026/10/Nov26v1.jpg", dec), files={dec: b"dec"})
        self.assertEqual(got, {("GONE", "2026-10"), ("UNCHANGED", "2026-11"), ("NEW", "2026-12")})
        self.assertEqual(code, 1)

    def test_old_month_removed_only_is_not_work(self):
        got, code = self.run_check(page(U + "2026/10/Nov26v1.jpg"))
        self.assertEqual(got, {("GONE", "2026-10"), ("UNCHANGED", "2026-11")})
        self.assertEqual(code, 0)

    def test_revised_version_is_changed(self):
        v2 = U + "2026/10/Nov26v2.jpg"
        got, code = self.run_check(page(U + "2026/09/Oct2026v2.jpg", v2), files={v2: b"nov v2"})
        self.assertIn(("CHANGED", "2026-11"), got)
        self.assertEqual(code, 1)

    def test_same_url_new_contents_is_changed(self):
        got, code = self.run_check(page(U + "2026/09/Oct2026v2.jpg", U + "2026/10/Nov26v1.jpg"),
                                   files={U + "2026/10/Nov26v1.jpg": b"nov edited"})
        self.assertIn(("CHANGED", "2026-11"), got)
        self.assertEqual(code, 1)

    def test_resized_copy_maps_to_original_upload(self):
        got, code = self.run_check(page(U + "2026/09/Oct2026v2-1024x560.jpg", U + "2026/10/Nov26v1.jpg"))
        self.assertEqual(got, {("UNCHANGED", "2026-10"), ("UNCHANGED", "2026-11")})

    def test_year_rollover(self):
        jan = U + "2026/12/January-2027.jpg"
        got, _ = self.run_check(page(U + "2026/10/Nov26v1.jpg", jan), files={jan: b"jan"})
        self.assertIn(("NEW", "2027-01"), got)

    def test_filename_without_month_is_unknown_until_recorded(self):
        odd = U + "2026/11/calendar-final.jpg"
        got, code = self.run_check(page(U + "2026/10/Nov26v1.jpg", odd), files={odd: b"dec"})
        self.assertIn(("UNKNOWN", "?"), got)
        self.assertEqual(code, 1)
        d = data()
        d["source_images"]["2026-12"] = {"url": odd, "sha256": sha(b"dec")}
        got, code = self.run_check(page(U + "2026/10/Nov26v1.jpg", odd), d=d, files={odd: b"dec"})
        self.assertIn(("UNCHANGED", "2026-12"), got)
        self.assertEqual(code, 0)

    def test_wrong_year_in_filename_once_recorded_by_url(self):
        typo = U + "2026/12/Jan26v1.jpg"  # really January 2027
        d = data()
        d["source_images"]["2027-01"] = {"url": typo, "sha256": sha(b"jan")}
        got, code = self.run_check(page(U + "2026/10/Nov26v1.jpg", typo), d=d, files={typo: b"jan"})
        self.assertIn(("UNCHANGED", "2027-01"), got)
        self.assertEqual(code, 0)

    def test_two_images_for_one_month_is_unknown(self):
        v2 = U + "2026/10/Nov26v2.jpg"
        got, code = self.run_check(page(U + "2026/10/Nov26v1.jpg", v2), files={v2: b"nov v2"})
        self.assertIn(("UNKNOWN", "?"), got)
        self.assertEqual(code, 1)

    def test_ignored_content_image_is_skipped(self):
        poster = U + "2026/10/pool-map.png"
        got, code = self.run_check(page(U + "2026/09/Oct2026v2.jpg", U + "2026/10/Nov26v1.jpg", poster),
                                   d=data(ignored_images=[poster]))
        self.assertEqual(code, 0)

    def test_layout_change_is_reported(self):
        _, code = self.run_check(page(U + "2026/10/Nov26v1.jpg", main=False))
        self.assertEqual(code, 2)
        _, code = self.run_check(page())
        self.assertEqual(code, 2)

    def test_month_words_inside_other_words_are_not_months(self):
        self.assertIsNone(check.month_from_filename(U + "summary2026.png", 2026))
        self.assertIsNone(check.month_from_filename(U + "Team-Photo-2025.jpg", 2026))
        self.assertEqual(check.month_from_filename(U + "Sept_2026.jpg", 2026), "2026-09")

    def test_bot_check_page_that_persists_is_not_a_change(self):
        def fetch(url):
            raise check.NotAnImage(url)
        with tempfile.TemporaryDirectory() as out:
            lines, code = check.check(page(U + "2026/09/Oct2026v2.jpg", U + "2026/10/Nov26v1.jpg"),
                                      data(), fetch, pathlib.Path(out), 2026)
        self.assertEqual(code, 3)
        self.assertNotIn("CHANGED", " ".join(lines))

    def test_site_down_while_downloading_an_image_is_not_a_change(self):
        def fetch(url):
            raise check.Unreachable(url + ": HTTP Error 503")
        with tempfile.TemporaryDirectory() as out:
            lines, code = check.check(page(U + "2026/09/Oct2026v2.jpg", U + "2026/10/Nov26v1.jpg"),
                                      data(), fetch, pathlib.Path(out), 2026)
        self.assertEqual(code, 3)
        self.assertIn("COULD NOT REACH", lines[0])

BOT_PAGE = b"<!DOCTYPE html><html><head><title>One moment, please...</title></head></html>"
PNG = b"\x89PNG\r\n\x1a\n" + b"\0" * 20

class DownloadTest(unittest.TestCase):
    def setUp(self):
        self.sleeps = []
        self.orig = check.get, check.time.sleep
        check.time.sleep = self.sleeps.append

    def tearDown(self):
        check.get, check.time.sleep = self.orig

    def serve(self, *bodies):
        replies = list(bodies)
        check.get = lambda url: replies.pop(0)

    def test_is_image(self):
        self.assertTrue(check.is_image(PNG))
        self.assertTrue(check.is_image(b"\xff\xd8\xff\xe0rest"))
        self.assertTrue(check.is_image(b"RIFF\0\0\0\0WEBPVP8 "))
        self.assertFalse(check.is_image(BOT_PAGE))
        self.assertFalse(check.is_image(b""))

    def test_bot_check_page_is_retried(self):
        self.serve(BOT_PAGE, PNG)
        self.assertEqual(check.get_image(U + "x.png"), PNG)
        self.assertEqual(len(self.sleeps), 1)

    def test_bot_check_page_every_time_raises(self):
        self.serve(*[BOT_PAGE] * 4)
        with self.assertRaises(check.NotAnImage):
            check.get_image(U + "x.png", tries=4)
        self.assertEqual(len(self.sleeps), 3)

    def test_page_without_main_is_retried(self):
        self.serve(BOT_PAGE, page(U + "2026/10/Nov26v1.jpg").encode())
        self.assertIn("<main", check.get_page())
        self.assertEqual(len(self.sleeps), 1)

class SiteDownTest(unittest.TestCase):
    """A site that's down or answers with an HTTP error is "nothing known" (exit 3), not exit 1."""
    def setUp(self):
        self.orig = urllib.request.urlopen

    def tearDown(self):
        urllib.request.urlopen = self.orig

    def fail_with(self, err):
        def urlopen(*args, **kwargs):
            raise err
        urllib.request.urlopen = urlopen

    def test_http_error_and_timeout_are_unreachable(self):
        for err in (urllib.error.HTTPError(check.PAGE, 503, "Service Unavailable", {}, None),
                    urllib.error.URLError("Name or service not known"), TimeoutError("timed out")):
            self.fail_with(err)
            with self.assertRaises(check.Unreachable):
                check.get(check.PAGE)

    def test_script_exits_3_when_the_page_cannot_be_reached(self):
        self.fail_with(urllib.error.HTTPError(check.PAGE, 503, "Service Unavailable", {}, None))
        with tempfile.TemporaryDirectory() as out:
            argv, sys.argv = sys.argv, ["check.py", out]
            try:
                with self.assertRaises(SystemExit) as done:
                    runpy.run_path(str(pathlib.Path(check.__file__)), run_name="__main__")
            finally:
                sys.argv = argv
        self.assertEqual(done.exception.code, 3)

class BuildTest(unittest.TestCase):
    """build.py, run on a copy of events.json, in a folder of its own."""
    def build(self, title):
        d = json.loads((pathlib.Path(__file__).parent / "events.json").read_text())
        d["all_day"] = [["2026-12-20", "2026-12-20", title, ""]]
        with tempfile.TemporaryDirectory() as tmp:
            shutil.copy(pathlib.Path(__file__).parent / "build.py", tmp)
            (pathlib.Path(tmp) / "events.json").write_text(json.dumps(d))
            subprocess.run([sys.executable, "-I", "build.py"], cwd=tmp, check=True, capture_output=True)
            return (pathlib.Path(tmp) / "xcel-grp5.ics").read_bytes()

    def test_long_lines_with_accents_stay_within_75_bytes(self):
        title = "Réunion des nageurs – Fête de fin d’année à la piscine DeNunzio, Université de Princeton, salle B"
        ics = self.build(title)
        self.assertTrue(all(len(line) <= 75 for line in ics.split(b"\r\n")), "a line is longer than 75 bytes")
        unfolded = ics.decode("utf-8").replace("\r\n ", "")
        self.assertIn("SUMMARY:" + title.replace(",", "\\,"), unfolded)

if __name__ == "__main__":
    unittest.main()
