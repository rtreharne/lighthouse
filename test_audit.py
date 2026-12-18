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

    def test_reader_refuses_api(self):
        rd = audit.Reader(page=None, base="https://c.example")
        with self.assertRaises(ValueError):
            rd.get("/api/v1/courses")


if __name__ == "__main__":
    unittest.main()
