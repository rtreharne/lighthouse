import unittest

import audit


class Tests(unittest.TestCase):
    def test_match_sis(self):
        for ok in ("BIOS101-202627", "BIOS399-202627", " BIOS250-202627 "):
            self.assertTrue(audit.match_sis(ok), ok)
        for bad in ("BIOS100-202627", "BIOS400-202627", "BIOS101-202628",
                    "BIOS101-202526", "BIOS101-2026", "CHEM101-202627", "", None):
            self.assertFalse(audit.match_sis(bad), bad)

    def test_year_wrap(self):
        old = audit.START_YEAR
        audit.START_YEAR = 99
        try:
            self.assertTrue(audit.match_sis("BIOS101-209900"))
        finally:
            audit.START_YEAR = old

    def test_scan_links_and_inputs(self):
        s = audit.scan('<a href="/courses/12">Bio <b>One</b></a><a href="/courses/12">dup</a>'
                       '<a href="/courses/9/assignments/5?x=1">A5</a>'
                       '<input type="text" value="BIOS101-202627" id="course_sis_source_id">')
        self.assertEqual(audit.link_ids(s, audit.RE_COURSE), {"12": "Bio One"})
        self.assertEqual(audit.link_ids(s, audit.RE_ASSIGNMENT), {"5": "A5"})
        self.assertEqual(s.inputs["course_sis_source_id"], "BIOS101-202627")

    def test_extract_env(self):
        html = ('<script>window.ENV = {"a": "}{", "ASSIGNMENT_OVERRIDES": '
                '[{"student_ids": [1, 2], "title": "2 students"}], "q": "\\"}"};</script>')
        env = audit.extract_env(html)
        self.assertEqual(env["ASSIGNMENT_OVERRIDES"][0]["student_ids"], [1, 2])
        self.assertIsNone(audit.extract_env("<p>no env</p>"))

    def test_panel_only_trusts_top_frame_of_canvas(self):
        host = "canvas.example"
        self.assertTrue(audit.trusted_frame("https://canvas.example/courses", True, host))
        self.assertFalse(audit.trusted_frame("https://canvas.example/courses", False, host))
        self.assertFalse(audit.trusted_frame("https://evil.example/courses", True, host))
        self.assertFalse(audit.trusted_frame("https://canvas.example.evil.test/", True, host))
        self.assertFalse(audit.trusted_frame("", True, host))

    def test_panel_script_is_bound_to_host(self):
        js = audit.render_panel("canvas.example")
        self.assertIn('const HOST = "canvas.example";', js)
        self.assertNotIn("__HOST__", js)
        self.assertNotIn("innerHTML", js)    # log lines hold course names: text only

    def test_panel_inlines_assets_as_data(self):
        js = audit.render_panel("canvas.example", b"abc", b"xyz")
        self.assertIn('"YWJj"', js)           # font, base64
        self.assertIn('"eHl6"', js)           # sketch, base64
        for placeholder in ("__HOST__", "__FONT__", "__SKETCH__"):
            self.assertNotIn(placeholder, js)
        self.assertNotIn("url(", js)          # nothing is fetched: Canvas's CSP has nothing to refuse

    def test_shipped_assets_exist(self):
        for name in ("cormorant-garamond-latin.woff2", "lighthouse.webp", "OFL.txt"):
            self.assertTrue((audit.ASSETS / name).is_file(), name)

    def test_dev_mode_is_never_the_default(self):
        self.assertEqual(audit.parse_args(["https://c.example"]), ("https://c.example", False))
        self.assertEqual(audit.parse_args(["https://c.example/", "--dev"]), ("https://c.example", True))
        self.assertEqual(audit.parse_args(["--dev", "https://c.example"]), ("https://c.example", True))
        for bad in ([], ["--dev"], ["http://c.example"], ["https://a", "https://b"]):
            self.assertIsNone(audit.parse_args(bad), bad)

    def test_panel_replaces_itself_when_reloaded(self):
        js = audit.PANEL_FILE.read_text(encoding="utf-8")
        self.assertIn("_lhStop", js)          # a hot swap must stop the old panel's polling

    def test_reader_refuses_api(self):
        rd = audit.Reader(page=None, base="https://c.example")
        with self.assertRaises(ValueError):
            rd.get("/api/v1/courses")


if __name__ == "__main__":
    unittest.main()
