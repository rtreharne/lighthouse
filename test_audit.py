import csv
import tempfile
import unittest
from pathlib import Path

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

    COURSES_HTML = """
    <table id="my_courses_table"><tr><th>Course</th></tr>
      <tr class="course-list-table-row ">
        <td class="course-list-star-column"><span class=" course-list-favoritable"><i class="course-list-favorite-icon icon-star"></i>
          <span class="screenreader-only">Click to remove Fake Course from the courses menu.</span></span></td>
        <th scope="row" class="course-list-course-title-column course-list-no-left-border ">
          <span aria-hidden="true" class="course-color-block"></span>
          <a href="/courses/101" title="x"><span class="name"> 202627-BIOS101 -  Intro   to Biology </span></a></th>
        <td class="course-list-nickname-column"> Bio one </td>
        <td class="course-list-term-column"> 2026-27 Academic Year </td>
        <td class="course-list-enrolled-as-column"> Teacher </td>
        <td class="course-list-published-column "><span title="published">Yes</span><span class="screenreader-only">This course has been published.</span></td>
      </tr>
      <tr class="course-list-table-row ">
        <td class="course-list-star-column"></td>
        <th class="course-list-course-title-column"><a href="/courses/102"><span class="name">(VITAL) - 202021-LIFE714 - Research Skills</span></a></th>
        <td class="course-list-nickname-column"> </td>
        <td class="course-list-term-column"><span class="screenreader-only">Default term</span></td>
        <td class="course-list-enrolled-as-column">Student</td>
        <td class="course-list-published-column "><span>No</span></td>
      </tr></table>
    <table id="past_enrollments_table">
      <tr class="course-list-table-row ">
        <td class="course-list-star-column"></td>
        <th class="course-list-course-title-column"><a href="/courses/101"><span class="name">dup of 101</span></a></th>
        <td class="course-list-term-column"> 2025-26 Academic Year </td>
      </tr>
      <tr class="course-list-table-row ">
        <td class="course-list-star-column"></td>
        <th class="course-list-course-title-column"><a href="/courses/103"><span class="name">Old Genetics</span></a></th>
        <td class="course-list-nickname-column"></td>
        <td class="course-list-term-column"> 2023-24 Academic Year </td>
        <td class="course-list-enrolled-as-column"> TA </td>
        <td class="course-list-published-column "><span>Yes</span></td>
      </tr></table>
    <table id="my_groups_table"><tr class="course-list-table-row"><th class="course-list-course-title-column"><a href="/courses/999"><span class="name">not a course</span></a></th></tr></table>"""

    def test_parse_courses(self):
        cs = audit.parse_courses(self.COURSES_HTML)
        self.assertEqual([c["id"] for c in cs], ["101", "102", "103"])    # no duplicates, groups ignored
        a, b, c = cs
        self.assertEqual(a["name"], "202627-BIOS101 - Intro to Biology")  # whitespace tidied
        self.assertEqual((a["nick"], a["term"], a["role"], a["pub"], a["section"], a["year"]),
                         ("Bio one", "2026-27 Academic Year", "Teacher", True, "current", 2026))
        self.assertEqual((b["term"], b["role"], b["pub"], b["year"]), ("", "Student", False, 2020))
        self.assertEqual((c["section"], c["role"], c["year"]), ("past", "TA", 2023))   # year from term

    def test_scope(self):
        cs = {n: {"name": n, "term": t} for n, t in [
            ("202627-LIFE101 - Cells", "2026-27 Academic Year"), ("202627-BIOS201 - Genes", "2026-27 Academic Year"),
            ("202526-BIOS201 - Genes", "2025-26 Academic Year"), ("202627-PSYC100 - Biosciences for life", ""),
            ("(VITAL) - 202021-LIFE714 - Old", ""), ("202526-NY-BIOS106PSEUDO1 - X", "")]}
        pick = lambda sc: [n for n, c in cs.items() if audit.in_scope(c, audit.clean_scope(sc))]
        self.assertEqual(audit.course_code("202627-BIOS101 - Cells"), "-BIOS101")
        self.assertEqual(audit.course_code("(VITAL) - 202021-LIFE714 - X"), "-LIFE714")
        self.assertEqual(audit.course_code("BIOS101 - Cells"), "BIOS101")
        # the code never matches the title: PSYC100's title says Biosciences and life
        self.assertEqual(pick({"codes": ["bios", "LIFE"]}),
                         ["202627-LIFE101 - Cells", "202627-BIOS201 - Genes", "202526-BIOS201 - Genes",
                          "(VITAL) - 202021-LIFE714 - Old", "202526-NY-BIOS106PSEUDO1 - X"])
        self.assertEqual(pick({"codes": ["BIOS", "LIFE"], "terms": ["202627"]}),
                         ["202627-LIFE101 - Cells", "202627-BIOS201 - Genes"])
        self.assertEqual(pick({"terms": ["2026-27"]}), pick({"terms": ["202627"]}))   # dashes do not matter
        self.assertEqual(len(pick({})), len(cs))                                      # no limit: everything
        self.assertEqual(audit.clean_scope({"codes": [" a ", "", 5], "terms": "junk"}), {"codes": ["a", "5"], "terms": []})
        self.assertEqual(audit.clean_scope(None), {"codes": [], "terms": []})
        self.assertEqual(len(audit.clean_scope({"codes": ["x"] * 99})["codes"]), audit.SCOPE_MAX[0])
        self.assertEqual(audit.clean_scope({"terms": ["x" * 500]})["terms"][0], "x" * audit.SCOPE_MAX[1])

    def test_admin_courses(self):
        rows = [{"href": "/courses/76915", "name": " 202425-BIOS101 -  Biology Core Concepts", "status": "Published",
                 "sis": "BIOS101-202425", "term": "2024-25 Academic Year"},
                {"href": "/courses/76915/settings", "name": "Settings for x", "status": "", "sis": "", "term": ""},
                {"href": "/courses/5", "name": "", "status": "Published", "sis": "", "term": ""},
                {"href": "/courses/9", "name": "202627-LIFE101 - Cells", "status": "Unpublished", "sis": "", "term": ""}]
        got = audit.admin_courses(rows)
        self.assertEqual([(c["id"], c["name"], c["pub"], c["role"], c["year"]) for c in got],
                         [("76915", "202425-BIOS101 - Biology Core Concepts", True, "Admin", 2024),
                          ("9", "202627-LIFE101 - Cells", False, "Admin", 2026)])
        scope = audit.clean_scope({"codes": ["BIOS"], "terms": ["202425"]})
        self.assertEqual([c["id"] for c in got if audit.in_scope(c, scope)], ["76915"])

    def test_admin_courses_merge_into_payload(self):
        mine = {"id": "1", "name": "202627-BIOS101 - A", "nick": "", "term": "2026-27", "role": "Teacher"}
        theirs = [dict(mine, id="1", role="Admin"), dict(mine, id="2", name="202627-BIOS201 - B", role="Admin"),
                  dict(mine, id="3", name="202627-ARCH103 - C", role="Admin")]
        old = (dict(audit.COURSES), dict(audit.SCOPE))
        try:
            audit.COURSES.update(list=[mine], admin=theirs)
            audit.SCOPE.update(codes=["BIOS"], terms=[])
            p = audit.courses_payload()
            self.assertEqual([(c["id"], c["role"]) for c in p["list"]], [("1", "Teacher"), ("2", "Admin")])
            self.assertEqual((p["admin"], p["total"]), (2, 3))      # mine wins; the ARCH one is limited out of the list
        finally:
            audit.COURSES.clear(); audit.COURSES.update(old[0])
            audit.SCOPE.clear(); audit.SCOPE.update(old[1])

    def test_extension_rows(self):
        course = {"id": "7", "name": "202627-BIOS101 - Cells"}
        env = {"ASSIGNMENT": {"due_at": "2027-01-11T11:00:00+00:00", "lock_at": "2027-01-18T11:00:00+00:00", "unlock_at": None},
               "ASSIGNMENT_OVERRIDES": [
                   {"id": 1, "student_ids": [10, 11], "students": [{"id": 10, "name": "A"}, {"id": 11, "name": "B"}],
                    "due_at": "2027-01-14T11:00:00+00:00", "lock_at": "2027-01-18T11:00:00+00:00"},
                   {"id": 2, "student_ids": [12], "due_at": "2027-01-11T11:00:00+00:00", "lock_at": "2027-01-25T11:00:00+00:00"},
                   {"id": 3, "student_ids": [13], "due_at": "2027-01-11T11:00:00+00:00", "lock_at": "2027-01-18T11:00:00+00:00"},
                   {"id": 4, "student_ids": [14], "unassign_item": True, "due_at": "2027-02-01T11:00:00+00:00"},
                   {"id": 5, "course_section_id": 9, "due_at": "2027-02-01T11:00:00+00:00"}]}
        rows = audit.extension_rows(course, "55", "Essay", env)
        self.assertEqual([r["student_canvas_id"] for r in rows], [10, 11, 12, 13])      # no section or unassign rows
        self.assertEqual([r["is_extension"] for r in rows], [True, True, True, False])
        self.assertEqual((rows[0]["due_days"], rows[0]["lock_days"], rows[0]["shared_with"]), (3.0, 0.0, 2))
        self.assertEqual((rows[0]["student_name"], rows[2]["student_name"], rows[2]["lock_days"]), ("A", "", 7.0))
        self.assertEqual(set(rows[0]), set(audit.COLUMNS))
        self.assertEqual(audit.shift(None, "2027-01-01T00:00:00Z"), (None, True))       # no base date: new date, no days
        self.assertEqual(audit.shift("2027-01-02T00:00:00Z", "2027-01-01T00:00:00Z"), (-1.0, False))
        self.assertEqual(audit.shift("x", "y"), (None, False))

    def test_get_many_refuses_api(self):
        rd = audit.Reader(None, "https://canvas.example.ac.uk")
        with self.assertRaises(ValueError):
            rd.get_many(["/courses/1/assignments/2/edit", "/api/v1/courses"])
        with self.assertRaises(ValueError):
            rd.get_many(["https://elsewhere.example/x"])

    def test_students(self):
        rows = [{"id": "1", "name": " Ada  Lovelace ", "login": "alovelace", "sis": "S-201234567", "section": "A", "role": "Student"},
                {"id": "2", "name": "Bo Tan", "login": "200000001@x.ac.uk", "sis": "", "section": "", "role": "Student"},
                {"id": "3", "name": "Teach Er", "login": "t", "sis": "T-123456789", "section": "", "role": "Teacher"},
                {"id": "1", "name": "dup", "login": "", "sis": "", "section": "", "role": "Student"},
                {"id": "", "name": "no link", "login": "", "sis": "", "section": "", "role": "Student"},
                {"id": "4", "name": "Cy Short", "login": "x", "sis": "S-12345", "section": "", "role": "Student (Inactive)"}]
        studs = audit.student_rows(rows)
        self.assertEqual([(s["id"], s["name"], s["number"]) for s in studs],
                         [("1", "Lovelace, Ada", "201234567"), ("2", "Tan, Bo", "200000001"), ("4", "Short, Cy", "")])
        idx = audit.build_index({"10": studs[:2], "11": studs[:1]})
        self.assertEqual(idx["1"]["courses"], ["10", "11"])
        self.assertEqual([e["name"] for e in audit.find_students(idx, "2012")], ["Lovelace, Ada"])      # number: contains
        self.assertEqual([e["name"] for e in audit.find_students(idx, "lace ada")], ["Lovelace, Ada"])
        self.assertEqual([e["name"] for e in audit.find_students(idx, "")], ["Lovelace, Ada", "Tan, Bo"])               # no query: everyone, by surname  # name: every word
        self.assertEqual(audit.find_students(idx, "zzz"), [])
        self.assertEqual(len(audit.find_students(idx, "  ")), 2)                      # blank: everyone

    def test_token(self):
        self.assertTrue(audit.token_ok(audit.TOKEN))
        for bad in (None, "", "x", audit.TOKEN[:-1], 5, "\u00e9" * 32):
            self.assertFalse(audit.token_ok(bad))
        self.assertIn(audit.TOKEN, audit.render_panel("canvas.example"))
        self.assertNotIn("__TOKEN__", audit.render_panel("canvas.example"))
        self.assertIn("other-secret", audit.render_panel("canvas.example", token="other-secret"))

    def test_student_detail_has_assignment_ids(self):
        import tempfile
        d = Path(tempfile.mkdtemp())
        res = d / "results.csv"
        row = dict.fromkeys(audit.COLUMNS, "")
        row.update(course_id="7", course_name="C", assignment_id="55", assignment_title="Essay",
                   student_canvas_id="9", shared_with="1", is_extension="True")
        with res.open("w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, audit.COLUMNS); w.writeheader(); w.writerow(row)
        old = (audit.RESULTS, dict(audit.STUDENTS))
        try:
            audit.RESULTS = res
            audit.STUDENTS.update(by_id={"9": {"id": "9", "name": "N", "sis": "", "number": "", "courses": ["7"]}}, courses={})
            ext = audit.student_detail("9")["extensions"]
            self.assertEqual((ext[0]["course_id"], ext[0]["assignment_id"]), ("7", "55"))
            self.assertIn("/courses/' + x.course_id + '/assignments/' + x.assignment_id", Path(audit.PANEL_FILE).read_text(encoding="utf-8"))
        finally:
            audit.RESULTS = old[0]
            audit.STUDENTS.clear(); audit.STUDENTS.update(old[1])

    def test_assignment_index(self):
        found = {"1": {"title": "Essay", "multi": False, "due": "2027-01-12T16:00:00.000Z"},
                 "2": {"title": "Old report", "multi": False, "due": "2020-01-01T10:00:00.000Z"},
                 "3": {"title": "Group task", "multi": True, "due": ""},
                 "4": {"title": "No deadline", "multi": False, "due": ""}}
        rows = audit.deadline_rows(found)
        self.assertEqual([r["id"] for r in rows], ["2", "1", "3"])          # no deadline dropped; dated first, oldest first
        old_cp, old_a = audit.courses_payload, dict(audit.ASSIGN)
        try:
            audit.courses_payload = lambda: {"list": [{"id": "7", "name": "BIOS1 Skills"}]}
            audit.ASSIGN.update(courses={"7": {"read": 0, "assignments": rows}, "8": {"read": 0, "assignments": rows}})
            r = audit.find_assignments("", now="2026-12-18T00:00")
            self.assertEqual([h["id"] for h in r["hits"]], ["1", "2", "3"])    # coming, then past, then undated; course 8 is outside the limit
            self.assertEqual((r["assignments"], r["read_courses"]), (3, 1))
            self.assertEqual([h["id"] for h in audit.find_assignments("bios1 essay")["hits"]], ["1"])   # words match title or course
            self.assertEqual(audit.find_assignments("nothing")["hits"], [])
        finally:
            audit.courses_payload = old_cp
            audit.ASSIGN.clear(); audit.ASSIGN.update(old_a)

    def test_progress_and_override_notes(self):
        self.assertIsNone(audit.progress_snapshot())
        audit.progress_start("Sweep", 10)
        try:
            audit.progress_done(3)
            snap = audit.progress_snapshot()
            self.assertEqual((snap["label"], snap["done"], snap["total"], snap["unit"]), ("Sweep", 3, 10, "courses"))
        finally:
            audit.progress_end()
        self.assertIsNone(audit.progress_snapshot())
        env = {"ASSIGNMENT": {"due_at": "2027-01-01T10:00:00Z", "lock_at": None},
               "ASSIGNMENT_OVERRIDES": [{"id": 5, "student_ids": [1], "students": [{"id": 1, "name": "Secret Name"}],
                                         "due_at": "2027-01-08T10:00:00Z"}]}
        rows = audit.extension_rows({"id": "7", "name": "C"}, "9", "Essay", env)
        notes = audit.override_notes("Essay", rows)
        self.assertEqual(len(notes), 1)
        self.assertIn("individual, 1 student", notes[0])
        self.assertIn("due +7", notes[0])
        self.assertNotIn("Secret", notes[0])                  # the log never carries student names

    def test_plan_steps(self):
        self.assertEqual(audit.plan_steps(["students", "courses", "nonsense", 5]), ["courses", "students"])   # fixed order, unknown ignored
        self.assertEqual(audit.plan_steps(["assignments", "extensions"]), ["extensions"])                   # the sweep reads them too
        self.assertEqual(audit.plan_steps(["submissions"]), ["assignments", "submissions"])                # needs the assignment list first
        self.assertEqual(audit.plan_steps(["extensions", "submissions"]), ["extensions", "submissions"])
        self.assertEqual(audit.plan_steps(["assignments"]), ["assignments"])
        self.assertEqual(audit.plan_steps(None), [])
        self.assertEqual(audit.plan_steps("courses"), [])

    def test_graphql_is_read_only(self):
        for name, q in audit.QUERIES.items():
            audit.check_query(q)                                              # every query on the list is a plain query
            self.assertNotRegex(q, r"(?i)\b(mutation|subscription)\b", name)
        for bad in ("mutation { x }", "  mutation($a: Int) { x }", "query { a } mutation { b }", "subscription { s }", "{ a }"):
            with self.assertRaises(ValueError):
                audit.check_query(bad)

        class Page:                                                           # a page that records what would be sent
            url = "https://canvas.example/courses/1"
            sent = []

            def evaluate(self, js, args):
                self.sent.append(args)
                return {"status": 200, "url": "", "body": {"data": {"ok": True}}}
        rd = audit.Reader(Page(), "https://canvas.example")
        self.assertEqual(rd.graphql("assignment", {"id": "5"}), {"ok": True})
        self.assertEqual(Page.sent[0][0], "/api/graphql")
        self.assertEqual(Page.sent[0][1], audit.QUERIES["assignment"])         # the text is ours, never the caller's
        with self.assertRaises(KeyError):
            rd.graphql("mutation { deleteEverything }")                        # not on the list: refused
        with self.assertRaises(ValueError):
            rd.get("/api/graphql")                                             # the REST rule is unchanged

    def test_submissions_parse_and_store(self):
        node = {"_id": "11", "attempt": 1, "grade": "62", "score": 62.0, "gradedAt": "2027-01-02T10:00:00Z", "state": "graded",
                "late": False, "missing": False, "excused": False, "gradingStatus": "graded",
                "user": {"_id": "7", "name": "Ada Lovelace", "sisId": "ab123456789x", "loginId": "ada"},
                "commentsConnection": {"nodes": [{"comment": "Well argued", "createdAt": "2027-01-03", "draft": False, "author": {"name": "Dr Marker"}}]},
                "rubricAssessmentsConnection": {"nodes": [{"score": 62.0, "assessor": {"name": "Dr Marker"}, "assessmentRatings": [
                    {"points": 8.0, "comments": "Clear", "description": "Good", "criterion": {"_id": "c1", "description": "Argument", "points": 10.0}}]}]}}
        x = audit.parse_submission(node)
        self.assertEqual((x["name"], x["number"], x["grade"], x["assessors"]), ("Lovelace, Ada", "123456789", "62", ["Dr Marker"]))
        self.assertEqual((x["comments"][0]["author"], x["marks"][0]["criterion"], x["marks"][0]["points"]), ("Dr Marker", "Argument", 8.0))
        self.assertEqual(audit.parse_submission({"_id": "1"})["marks"], [])                     # a bare submission does not break it
        self.assertEqual(audit.submissions_summary([x]), {"n": 1, "graded": 1, "with_rubric": 1, "comments": 1, "graders": 1})
        import tempfile
        old = (audit.SUBS_DIR, audit.SUBS_INDEX, dict(audit.SUBS))
        try:
            d = Path(tempfile.mkdtemp())
            audit.SUBS_DIR, audit.SUBS_INDEX = d, d / "index.json"
            audit.write_json(d / "5.json", {"course_id": "9", "course_name": "C", "title": "Essay", "submissions": [x]})
            audit.SUBS.update(index={"5": {"course_id": "9", "course_name": "C", "title": "Essay", "read_at": 1.0, "skipped": "",
                                           **audit.submissions_summary([x])}}, version=1)
            p = audit.submissions_payload({"assignment_id": "5", "query": "ada"})
            self.assertEqual((p["matches"], p["hits"][0]["grader"], p["hits"][0]["marks"]), (1, "Dr Marker", 1))
            self.assertEqual(audit.submissions_payload({"assignment_id": "5", "query": "zzz"})["hits"], [])
            self.assertEqual(audit.submission_detail({"assignment_id": "5", "id": "11"})["comments"][0]["text"], "Well argued")
            self.assertEqual(audit.student_submissions("7")[0]["title"], "Essay")
            self.assertIn("Argument: 8.0/10.0 (Good) - Clear", audit.submissions_csv({"assignment_id": "5"}))
            self.assertIn("Argument", audit.submissions_csv({"assignment_id": "5", "kind": "marks"}))
            self.assertIsNone(audit.submissions_csv({"assignment_id": "99"}))
        finally:
            audit.SUBS_DIR, audit.SUBS_INDEX = old[0], old[1]
            audit.SUBS.clear(); audit.SUBS.update(old[2]); audit._SUBS_CACHE.clear()

    def test_moderation_report(self):
        import tempfile

        def sub(i, score, marker, crit=2, scored=2, state="graded", ok=True):
            return {"id": str(i), "user_id": str(i), "name": f"S{i}", "number": "", "grade": None if score is None else str(score), "score": score,
                    "excused": False, "late": False, "missing": False, "submitted_at": "2027-01-0%dT10:00:00Z" % (1 + i % 8), "state": state,
                    "assessors": [marker] if marker else [], "comments": [],
                    "marks": [{"assessor": marker, "criterion": f"c{k}", "points": 1.0 if k < scored else None} for k in range(crit)] if marker else []}
        subs = [sub(i, 34 + 2 * i, "A") for i in range(8)] + [sub(10 + i, 60 + i, "B") for i in range(8)]
        subs += [sub(30, None, None, state="submitted"), sub(31, 70, "B", scored=1)]
        old = (audit.SUBS_DIR, audit.SUBS_INDEX, dict(audit.SUBS), audit.MOD_DIR)
        try:
            d = Path(tempfile.mkdtemp())
            audit.SUBS_DIR, audit.SUBS_INDEX, audit.MOD_DIR = d, d / "index.json", d / "mod"
            audit.write_json(d / "9.json", {"course_id": "1", "course_name": "C", "title": "T", "points": 100,
                                            "rubric": {"criteria": [{}, {}]}, "submissions": subs})
            audit.SUBS.update(index={"9": {"read_at": 5.0, "skipped": ""}})
            audit._SUBS_CACHE.clear()
            r = audit.moderation_report({"assignment_id": "9"})
            self.assertEqual((r["graded"], r["level"], r["boundary"]), (17, "ug", 40.0))
            self.assertEqual(r["fails"], 3)                                   # 34, 36, 38 are under 40
            self.assertEqual(audit.moderation_report({"assignment_id": "9", "level": "pg"})["fails"], 8)   # 34..48 all under 50
            self.assertEqual(r["outstanding"]["n"], 1)
            self.assertEqual((r["rubric"]["n"], r["rubric"]["list"][0]["problem"]), (1, "1 of 2 criteria scored"))
            b, a = r["markers"]                                               # most marks first: B has nine
            self.assertEqual((a["name"], b["name"]), ("A", "B"))
            self.assertTrue(a["flag"] and b["flag"] and a["drift"] < 0 < b["drift"])
            self.assertEqual(audit.box_stats([(1, "a", "x"), (2, "b", "y"), (3, "c", "z"), (100, "d", "w")])["outliers"][0]["id"], "d")
            self.assertIsNone(audit.moderation_report({"assignment_id": "404"}))
            sm = r["sample"]                                                  # UG: 3 fails + one from 40-50, 60-70 and 70+ (none in 50-60)
            self.assertEqual([b["picked"] for b in sm["bands"]], [3, 1, 0, 1, 1])
            self.assertEqual(sorted(x["band"] for x in sm["rows"]).count("Fail"), 3)
            self.assertEqual(len(sm["rows"]), 6)
            self.assertEqual([x["id"] for x in audit.moderation_report({"assignment_id": "9"})["sample"]["rows"]], [x["id"] for x in sm["rows"]])   # the draw is kept
            pick = sm["rows"][-1]["id"]
            self.assertTrue(audit.save_review_note({"assignment_id": "9", "id": pick, "checked": True, "notes": "second look"}))
            self.assertIsNone(audit.save_review_note({"assignment_id": "9", "id": "999"}))
            self.assertIsNone(audit.save_review_note({"assignment_id": "../x", "id": pick}))
            back = [x for x in audit.moderation_report({"assignment_id": "9"})["sample"]["rows"] if x["id"] == pick][0]
            self.assertEqual((back["checked"], back["notes"]), (True, "second look"))
            self.assertEqual(len(audit.moderation_report({"assignment_id": "9", "level": "pg"})["sample"]["rows"]), 10)   # 8 fails + 60-70 + 70+
        finally:
            audit.SUBS_DIR, audit.SUBS_INDEX, audit.MOD_DIR = old[0], old[1], old[3]
            audit.SUBS.clear(); audit.SUBS.update(old[2]); audit._SUBS_CACHE.clear()

    def test_installer_and_browser_lookup(self):
        import importlib.util, os, tempfile
        spec = importlib.util.spec_from_file_location("lh_install", Path(__file__).parent / "tools" / "install.py")
        inst = importlib.util.module_from_spec(spec); spec.loader.exec_module(inst)
        n = inst.normalise_url
        self.assertEqual(n("https://Canvas.Example.ac.uk/courses/5"), "https://canvas.example.ac.uk")
        self.assertEqual(n(" canvas.example.ac.uk "), "https://canvas.example.ac.uk")
        self.assertEqual(n("\"https://canvas.example.ac.uk/\""), "https://canvas.example.ac.uk")
        for bad in ("", "http://canvas.example.ac.uk", "nonsense", "a b.com", None):
            self.assertIsNone(n(bad))
        from unittest import mock
        answers = iter(["nope", "canvas.example.ac.uk"])
        with mock.patch.object(inst.sys, "stdin", mock.Mock(isatty=lambda: True)), mock.patch("builtins.input", lambda _p: next(answers)):
            self.assertEqual(inst.ask_url(), "https://canvas.example.ac.uk")
        exe = audit.find_chrome()
        self.assertTrue(exe is None or os.path.exists(exe))
        old = os.environ.get("XDG_DATA_HOME")
        try:
            d = tempfile.mkdtemp()
            os.environ["XDG_DATA_HOME"] = d
            inst.linux_shortcuts("https://canvas.example.ac.uk", False)
            f = Path(d) / "applications" / "lighthouse.desktop"
            text = f.read_text(encoding="utf-8")
            self.assertIn("Exec=", text); self.assertIn("audit.py", text); self.assertIn("https://canvas.example.ac.uk", text)
            inst.linux_shortcuts("https://canvas.example.ac.uk", True)
            self.assertFalse(f.exists())
        finally:
            os.environ.pop("XDG_DATA_HOME", None) if old is None else os.environ.update(XDG_DATA_HOME=old)

    def test_canvas_site_switch_and_forget(self):
        import tempfile
        c = audit.clean_canvas_url
        self.assertEqual(c("https://liverpool.beta.instructure.com/"), "https://liverpool.beta.instructure.com")
        self.assertEqual(c(" Canvas.Example.ac.uk/courses/5 "), "https://canvas.example.ac.uk")
        for bad in ("", None, "http://x.ac.uk", "nonsense", "https://a b.com", "https://user@evil.com", 5):
            self.assertIsNone(c(bad))
        old = (audit.DATA, audit.SITE_FILE, audit.SITES, audit.SETTINGS_FILE)
        try:
            d = Path(tempfile.mkdtemp())
            audit.DATA, audit.SITE_FILE, audit.SITES, audit.SETTINGS_FILE = d, d / "site.txt", d / "sites", d / "settings.json"
            (d / "profile").mkdir(); (d / "profile" / "login").write_text("keep")
            (d / "courses.json").write_text("live courses"); (d / "submissions").mkdir(); (d / "submissions" / "1.json").write_text("live subs")
            # files from before sites were tracked belong to the address the program was started with
            audit.switch_site("canvas.live.ac.uk", "canvas.live.ac.uk")
            self.assertEqual((d / "site.txt").read_text(), "canvas.live.ac.uk")
            self.assertTrue((d / "courses.json").exists())
            # another site: the live files are put away, and the profile stays
            audit.switch_site("liverpool.beta.instructure.com", "canvas.live.ac.uk")
            self.assertFalse((d / "courses.json").exists() or (d / "submissions").exists())
            self.assertEqual((d / "sites" / "canvas.live.ac.uk" / "courses.json").read_text(), "live courses")
            self.assertEqual((d / "profile" / "login").read_text(), "keep")
            (d / "courses.json").write_text("beta courses")
            # and back again: each site gets its own files back
            audit.switch_site("canvas.live.ac.uk", "canvas.live.ac.uk")
            self.assertEqual((d / "courses.json").read_text(), "live courses")
            self.assertEqual((d / "submissions" / "1.json").read_text(), "live subs")
            self.assertEqual((d / "sites" / "liverpool.beta.instructure.com" / "courses.json").read_text(), "beta courses")
            # forget everything: all sites' data goes; the address, the login and the site marker stay
            audit.save_settings({"url": "https://liverpool.beta.instructure.com"})
            self.assertGreater(audit.forget_everything(), 0)
            self.assertEqual(sorted(p.name for p in d.iterdir()), ["profile", "settings.json", "site.txt"])
            self.assertEqual(audit.load_settings()["url"], "https://liverpool.beta.instructure.com")
        finally:
            audit.DATA, audit.SITE_FILE, audit.SITES, audit.SETTINGS_FILE = old

    def test_extension_plan_preview(self):
        def row(aid, sid, lock=7, due=0):
            return {"student_canvas_id": sid, "assignment_id": aid, "course_id": "1", "lock_days": str(lock), "due_days": str(due), "base_due": ""}
        courses = {"1": {"name": "202627-BIOS1 - Course", "assignments": [
            {"id": "10", "title": "Report", "due": "2999-01-01T10:00:00Z", "multi": False},     # upcoming, already has the override
            {"id": "11", "title": "Quiz-like", "due": "2999-02-01T10:00:00Z", "multi": False},   # upcoming, nobody extended: exempt
            {"id": "12", "title": "Old", "due": "2000-01-01T10:00:00Z", "multi": False},         # past
            {"id": "13", "title": "Multi", "due": "", "multi": True}]}}
        enrolled = {"1": [{"id": i, "name": "S" + i, "number": "9" + i} for i in ("1", "2", "3", "5")]}
        # s1 and s2 are on the upcoming override, s5 only on the past one; s3 has no extension anywhere; s4 is not enrolled
        rows = [row("10", "1"), row("10", "2"), row("10", "4"), row("12", "5"), row("12", "1", lock=14), row("12", "1", lock=14)]
        p = audit.extension_plan_from(rows, courses, enrolled, {}, 7, "2026-12-19T12:00")
        by = {r["id"]: r for r in p["assignments"]}
        self.assertEqual(p["entitled"], 4)                                    # s1, s2, s4, s5
        self.assertEqual({s["id"]: s["days"] for s in p["students"]}["1"], 14)   # their most common shift
        self.assertEqual((by["10"]["state"], by["11"]["state"], by["12"]["state"], by["13"]["state"]), ("included", "exempt", "past", "exempt"))
        self.assertEqual([x["id"] for x in by["10"]["add"]], ["5"])           # s5 is entitled and enrolled but not on this override; s4 is not enrolled
        self.assertEqual((by["11"]["add_n"], by["12"]["add_n"]), (0, 0))      # exempt and past assignments are never touched
        self.assertEqual(p["additions"], 1)
        # the owner's choices win: exempt the included one, include the exempt one (which then needs a new override)
        q = audit.extension_plan_from(rows, courses, enrolled, {"10": True, "11": False}, 7, "2026-12-19T12:00")
        by = {r["id"]: r for r in q["assignments"]}
        self.assertEqual((by["10"]["state"], by["10"]["add_n"]), ("exempt (you)", 0))
        self.assertEqual((by["11"]["state"], by["11"]["new_override"], by["11"]["add_n"]), ("included (you)", True, 3))   # s1, s2, s5
        # a close date that moves later and a due date that moves too is counted so the owner can see it
        self.assertEqual(audit.extension_plan_from([row("10", "1", due=2)], courses, enrolled, {}, 7, "2026-12-19T12:00")["moved_due"], 1)

    def test_extension_writer_guards(self):
        self.assertTrue(audit.writes_allowed("liverpool.beta.instructure.com"))
        self.assertFalse(audit.writes_allowed("canvas.liverpool.ac.uk"))
        self.assertFalse(audit.writes_allowed(""))
        def env(overrides, lock="2027-01-18T11:00:00+00:00"):
            return {"ASSIGNMENT": {"due_at": "2027-01-11T11:00:00+00:00", "lock_at": lock, "unlock_at": None}, "ASSIGNMENT_OVERRIDES": overrides}
        ext = {"id": 1, "student_ids": [3, 1, 2], "due_at": "2027-01-11T11:00:00+00:00", "lock_at": "2027-01-25T11:00:00+00:00", "unlock_at": None}
        other = {"id": 2, "student_ids": [9], "due_at": "2027-01-11T11:00:00+00:00", "lock_at": "2027-01-18T11:00:00+00:00", "unlock_at": None}
        e = env([other, ext])
        self.assertEqual(audit.pick_extension_override(e), 1)                       # the one that closes later
        self.assertIsNone(audit.pick_extension_override(env([other])))              # none
        self.assertIsNone(audit.pick_extension_override(env([ext, dict(ext, id=5)])))   # two: refuse
        self.assertIsNone(audit.pick_extension_override(env([dict(ext, unassign_item=True)])))
        self.assertIsNone(audit.pick_extension_override(env([ext], lock=None)))     # no base close date
        prior = audit.override_state(e)
        self.assertEqual(prior[0][1]["student_ids"], ["1", "2", "3"])
        def after(ids, **kw):
            return audit.override_state(env([other, dict(ext, student_ids=ids, **kw)]))
        self.assertEqual(audit.check_after(prior, after([1, 2, 3, 4]), 1, ["4"]), [])
        self.assertTrue(audit.check_after(prior, after([1, 2, 3, 4, 5]), 1, ["4"]))            # an extra student
        self.assertTrue(audit.check_after(prior, after([1, 2, 3]), 1, ["4"]))                  # the student is missing
        self.assertTrue(audit.check_after(prior, after([1, 2, 3, 4], lock_at="2027-02-01T11:00:00+00:00"), 1, ["4"]))   # the close date moved
        self.assertTrue(audit.check_after(prior, audit.override_state(env([ext])), 1, []))     # an override vanished
        # inactive or pending people are not assignable, so the preview never plans them
        rows = [{"student_canvas_id": "1", "assignment_id": "10", "course_id": "1", "lock_days": "7", "due_days": "0", "base_due": ""}]
        courses = {"1": {"name": "C", "assignments": [{"id": "10", "title": "T", "due": "2999-01-01T10:00:00Z", "multi": False}]}}
        enrolled = {"1": [{"id": "1", "name": "A", "number": "1"}, {"id": "2", "name": "B", "number": "2", "status": "Inactive"}]}
        rows.append(dict(rows[0], student_canvas_id="2", assignment_id="99"))
        p = audit.extension_plan_from(rows, courses, enrolled, {}, 7, "2026-12-19T12:00")
        self.assertEqual(p["additions"], 0)
        self.assertEqual(audit.student_rows([{"id": "5", "role": "Student", "name": "N", "status": "Inactive"}])[0]["status"], "Inactive")

    def test_created_override_check(self):
        base = {"due_at": "2027-01-11T11:00:00+00:00", "lock_at": "2027-01-18T11:00:00+00:00", "unlock_at": None}
        other = {"id": 7, "student_ids": ["9"], "unassign": False, "due_at": None, "lock_at": None, "unlock_at": None}
        prior = ([other], base)
        def new(**kw):
            o = {"id": 8, "student_ids": ["1", "2"], "unassign": False, "due_at": "2027-01-11T11:00:00Z", "lock_at": "2027-01-25T11:00:00+00:00", "unlock_at": None}
            o.update(kw)
            return ([other, o], base)
        self.assertEqual(audit.check_created(prior, new(), ["2", "1"], 7), [])                      # as intended (Z and +00:00 are the same time)
        self.assertTrue(audit.check_created(prior, new(student_ids=["1"]), ["1", "2"], 7))          # a student missing
        self.assertTrue(audit.check_created(prior, new(due_at="2027-01-12T11:00:00+00:00"), ["1", "2"], 7))   # the due date moved
        self.assertTrue(audit.check_created(prior, new(lock_at="2027-02-01T11:00:00+00:00"), ["1", "2"], 7))  # wrong number of days
        self.assertEqual(audit.check_created(prior, new(lock_at="2027-01-25T12:00:00+00:00"), ["1", "2"], 7), [])   # an hour of clock change is allowed
        self.assertTrue(audit.check_created(prior, ([other], base), ["1", "2"], 7))                 # nothing was created
        self.assertTrue(audit.check_created(prior, ([dict(other, student_ids=["9", "5"]), new()[0][1]], base), ["1", "2"], 7))   # an old override changed
        self.assertTrue(audit.check_created(prior, (new()[0], dict(base, lock_at="2027-01-19T11:00:00+00:00")), ["1", "2"], 7))  # the assignment's dates changed

    def test_default_days_and_exempt_choices(self):
        import tempfile
        old = (audit.DATA, audit.SETTINGS_FILE, audit.EXT_FILE)
        try:
            d = Path(tempfile.mkdtemp())
            audit.DATA, audit.SETTINGS_FILE, audit.EXT_FILE = d, d / "settings.json", d / "extensions.json"
            self.assertEqual(audit.default_days(), 7)
            self.assertEqual(audit.set_default_days({"days": "10"}), {"days": 10})
            self.assertEqual(audit.default_days(), 10)
            for bad in ({"days": 0}, {"days": "x"}, {"days": 999}, None):
                self.assertIn("error", audit.set_default_days(bad))
            self.assertEqual(audit.default_days(), 10)
            audit.save_settings(dict(audit.load_settings(), url="https://x.example.ac.uk"))
            audit.set_default_days({"days": 3})
            self.assertEqual(audit.load_settings()["url"], "https://x.example.ac.uk")      # the address survives
            self.assertEqual(audit.set_exempt({"assignment_id": "5", "exempt": True}), {"exempt": True})
            self.assertEqual(audit.load_exempt(), {"5": True})
            self.assertEqual(audit.set_exempt({"assignment_id": "5", "exempt": None}), {"exempt": None})
            self.assertEqual(audit.load_exempt(), {})
            self.assertIsNone(audit.set_exempt({"assignment_id": "../x", "exempt": True}))
        finally:
            audit.DATA, audit.SETTINGS_FILE, audit.EXT_FILE = old

    def test_account_links(self):
        links = [("/accounts/409", "School of Biosciences"), ("/accounts/409/sub_accounts", "0"),
                 ("/accounts/409/settings#tab-settings", "Settings for School of Biosciences"),
                 ("/accounts/502/", " School of  Life Sciences 201617 "), ("/accounts/409", "again"),
                 ("/accounts/7", ""), ("/courses/1", "not an account"), (None, "x")]
        self.assertEqual(audit.account_links(links),
                         [{"id": "409", "name": "School of Biosciences"},
                          {"id": "502", "name": "School of Life Sciences 201617"}])

    def test_year_groups(self):
        g = audit.year_group
        self.assertEqual([g("202627-BIOS101 - Cells"), g("202627-BIOS203 - X"), g("202627-BIOS399 - X"), g("202627-BIOS410 - X"), g("(VITAL) - 202627-LIFE714 - X")],
                         ["1", "2", "3", "m", "m"])
        self.assertEqual([g("202627-LIFE101 - X"), g("202627-LIFE207 - X"), g("No code at all"), g("202627-BIOS001 - X")], ["1", "2", "", ""])
        self.assertEqual(audit.clean_year("M"), "m")
        self.assertEqual(audit.clean_year("9"), "")
        self.assertEqual(audit.clean_year(None), "")

    def test_year_filter_students_and_courses(self):
        old = (dict(audit.COURSES), dict(audit.SCOPE), dict(audit.STUDENTS), dict(audit.VIEW))
        try:
            cs = [{"id": "1", "name": "202627-BIOS101 - A", "term": ""}, {"id": "2", "name": "202627-BIOS203 - B", "term": ""},
                  {"id": "3", "name": "202526-BIOS203 - C", "term": ""}]
            st = lambda i: {"id": i, "name": "N" + i, "sis": "", "number": "", "role": "Student"}
            audit.COURSES.update(list=cs, admin=[])
            audit.SCOPE.update(codes=[], terms=[])
            courses = {"1": {"students": [st("a"), st("b")]}, "2": {"students": [st("b"), st("c")]}, "3": {"students": [st("d")]}}
            audit.STUDENTS.update(courses=courses, by_id=audit.build_index({k: v["students"] for k, v in courses.items()}), version=77)
            sy = audit.student_years()
            self.assertEqual({k: sorted(v) for k, v in sy.items()}, {"a": ["1"], "b": ["1", "2"], "c": ["2"]})   # d is only on last year's course
            keep, audit.VIEW_FILE = audit.VIEW_FILE, Path(tempfile.mkdtemp()) / "v.json"
            try:
                self.assertEqual(audit.set_year("2"), "2")
                self.assertEqual([c["id"] for c in audit.courses_view()["list"]], ["2", "3"])
                self.assertEqual(sorted(h["id"] for h in audit.students_payload("n")["hits"]), ["b", "c"])
                self.assertEqual(audit.students_payload("n")["people"], 2)
                self.assertEqual(audit.set_year("junk"), "")
                self.assertEqual(len(audit.students_payload("n")["hits"]), 4)
            finally:
                audit.VIEW_FILE = keep
        finally:
            audit.COURSES.clear(); audit.COURSES.update(old[0]); audit.SCOPE.clear(); audit.SCOPE.update(old[1])
            audit.STUDENTS.clear(); audit.STUDENTS.update(old[2]); audit.VIEW.clear(); audit.VIEW.update(old[3])
            audit._YEAR_CACHE.update(key=None, map={})

    def test_log_updates_the_preview_rows(self):
        base = [{"course_id": "1", "assignment_id": "7", "student_canvas_id": "a", "lock_days": "7"}]
        applied = {"status": "applied", "when": 200, "assignment_id": "7", "course_id": "1", "added": ["b", "c"], "prior_dates": {"due_at": "2027-01-11T11:00:00+00:00"}}
        rows = audit.apply_log_to_rows(base, [applied], 100, 7)                          # applied after the read: counted
        self.assertEqual(sorted(r["student_canvas_id"] for r in rows), ["a", "b", "c"])
        self.assertEqual(len(audit.apply_log_to_rows(base, [applied], 300, 7)), 1)       # the read is newer: already in the rows
        into = dict(applied, override_index=0, prior=[{"student_ids": ["z"]}])           # added to an override that already held z
        self.assertEqual(sorted(r["student_canvas_id"] for r in audit.apply_log_to_rows(base, [into], 100, 7)), ["a", "b", "c", "z"])
        before = dict(applied, status="undone", when=50, undone_at=200, added=["a"])      # applied before the read, undone after it
        self.assertEqual(audit.apply_log_to_rows(base, [before], 100, 7), [])
        self.assertEqual(len(audit.apply_log_to_rows(base, [dict(applied, status="undone", undone_at=250)], 100, 7)), 1)   # applied and undone after the read: nothing to do
        self.assertEqual(len(audit.apply_log_to_rows(base, [dict(applied, status="planned")], 100, 7)), 1)

    def test_ad_hoc_overrides_are_ignored(self):
        def row(aid, sid, size, lock=7):
            return {"student_canvas_id": sid, "assignment_id": aid, "course_id": "1", "lock_days": str(lock), "due_days": "0", "base_due": "", "shared_with": str(size)}
        courses = {"1": {"name": "202627-BIOS1 - Course", "assignments": [
            {"id": "10", "title": "Has the cohort override", "due": "2999-01-01T10:00:00Z", "multi": False},
            {"id": "11", "title": "Only an ad hoc one", "due": "2999-02-01T10:00:00Z", "multi": False},
            {"id": "12", "title": "Another", "due": "2999-03-01T10:00:00Z", "multi": False}]}}
        enrolled = {"1": [{"id": i, "name": "S" + i, "number": "9" + i} for i in ("1", "2", "3", "4", "5")]}
        cohort = [row("10", "1", 3), row("10", "2", 3), row("10", "3", 3)]
        adhoc = [row("11", "4", 1)]                                   # one student, one assignment, nothing else
        p = audit.extension_plan_from(cohort + adhoc, courses, enrolled, {}, 7, "2026-12-19T12:00", 3)
        self.assertEqual(p["entitled"], 3)                            # s4 is ignored
        self.assertEqual([x["id"] for x in p["ignored"]], ["4"])
        states = {r["id"]: r["state"] for r in p["assignments"]}
        self.assertEqual((states["10"], states["11"], states["12"]), ("included", "exempt", "exempt"))   # the ad hoc override does not make 11 included
        self.assertEqual(next(r for r in p["assignments"] if r["id"] == "10")["add_n"], 0)
        # with no minimum the old behaviour: s4 is entitled and assignment 11 is included
        q = audit.extension_plan_from(cohort + adhoc, courses, enrolled, {}, 7, "2026-12-19T12:00", 1)
        self.assertEqual(q["entitled"], 4)
        self.assertEqual({r["id"]: r["state"] for r in q["assignments"]}["11"], "included")
        # the repeat rule: the same student on small overrides of two assignments counts as having a plan
        r2 = audit.extension_plan_from(cohort + adhoc + [row("12", "4", 1)], courses, enrolled, {}, 7, "2026-12-19T12:00", 3)
        self.assertEqual(r2["entitled"], 4)
        self.assertEqual(r2["ignored"], [])
        # a student ad hoc on an assignment is not added to its cohort override again when entitled
        both = audit.extension_plan_from(cohort + [row("10", "5", 1)] + [row("12", "5", 1), row("11", "5", 1)], courses, enrolled, {}, 7, "2026-12-19T12:00", 3)
        self.assertEqual(next(r for r in both["assignments"] if r["id"] == "10")["add_n"], 0)       # s5 already has an extension on 10
        env = lambda ovs: {"ASSIGNMENT": {"lock_at": "2027-01-18T11:00:00+00:00"}, "ASSIGNMENT_OVERRIDES": ovs}
        big = {"student_ids": ["1", "2", "3"], "lock_at": "2027-01-25T11:00:00+00:00"}
        one = {"student_ids": ["9"], "lock_at": "2027-01-30T11:00:00+00:00"}
        self.assertIsNone(audit.pick_extension_override(env([big, one])))                          # two overrides: refused when every size counts
        self.assertEqual(audit.pick_extension_override(env([one, big]), 3), 1)                    # the ad hoc one is ignored

    def test_min_override_setting(self):
        old = audit.SETTINGS_FILE
        try:
            audit.SETTINGS_FILE = Path(tempfile.mkdtemp()) / "settings.json"
            self.assertEqual(audit.min_override(), 3)
            self.assertEqual(audit.set_min_override({"n": 5}), {"n": 5})
            self.assertEqual(audit.min_override(), 5)
            self.assertIn("error", audit.set_min_override({"n": 0}))
            self.assertIn("error", audit.set_min_override("x"))
            self.assertEqual(audit.min_override(), 5)
        finally:
            audit.SETTINGS_FILE = old

    def test_support_plan_students_are_added_everywhere(self):
        def row(aid, sid):
            return {"student_canvas_id": sid, "assignment_id": aid, "course_id": "1", "lock_days": "7", "due_days": "0", "base_due": "", "shared_with": "5"}
        courses = {"1": {"name": "202627-BIOS1 - Course", "assignments": [
            {"id": "10", "title": "Offers extensions", "due": "2999-01-01T10:00:00Z"},
            {"id": "11", "title": "Exempt", "due": "2999-02-01T10:00:00Z"},
            {"id": "12", "title": "Closed", "due": "2000-01-01T10:00:00Z"}]},
            "2": {"name": "202627-BIOS2 - Other", "assignments": [{"id": "20", "title": "Elsewhere", "due": "2999-01-01T10:00:00Z"}]}}
        enrolled = {"1": [{"id": "1", "name": "A", "number": "91"}, {"id": "9", "name": "P", "number": "99"}], "2": [{"id": "1", "name": "A", "number": "91"}]}
        rows = [row("10", "1")]
        p = audit.extension_plan_from(rows, courses, enrolled, {}, 7, "2026-12-19T12:00", 3, plans={"9"})
        self.assertEqual(p["entitled"], 2)
        a = {r["id"]: r for r in p["assignments"]}
        self.assertEqual([x["id"] for x in a["10"]["add"]], ["9"])              # added where extensions are offered
        self.assertEqual(a["11"]["add_n"], 0)                                    # not where exempt
        self.assertEqual(a["12"]["add_n"], 0)                                    # nor where closed
        self.assertEqual(a["20"]["add_n"], 0)                                    # nor in a course with no extensions at all (exempt)
        self.assertTrue(next(s for s in p["students"] if s["id"] == "9")["plan"])
        self.assertEqual(audit.extension_plan_from(rows, courses, enrolled, {}, 7, "2026-12-19T12:00", 3)["entitled"], 1)

    def test_surname_first(self):
        f = audit.surname_first
        self.assertEqual(f("Steven Ditchfield (He/Him or They/Them)"), "Ditchfield, Steven")
        self.assertEqual(f("Ada Augusta King  Lovelace"), "Lovelace, Ada Augusta King")
        self.assertEqual(f("Jan van der Berg"), "van der Berg, Jan")
        self.assertEqual(f("Lovelace, Ada"), "Lovelace, Ada")            # already surname first: unchanged
        self.assertEqual(f(f("Bo Tan")), "Tan, Bo")                      # idempotent
        self.assertEqual(f("Madonna"), "Madonna")
        self.assertEqual(f(""), "")

    def test_removal_bookkeeping(self):
        prior = ([{"id": "o1", "student_ids": ["1", "2", "3"], "unassign": False, "due_at": "d", "unlock_at": None, "lock_at": "l"}], {"due_at": "d", "lock_at": "l0"})
        after = ([dict(prior[0][0], student_ids=["1", "3"])], prior[1])
        self.assertEqual(audit.check_after(prior, after, 0, [], ["2"]), [])
        self.assertTrue(audit.check_after(prior, after, 0, [], ["3"]))                 # the wrong student came off
        self.assertTrue(audit.check_after(prior, prior, 0, [], ["2"]))                 # nothing came off
        rows = [{"assignment_id": "10", "student_canvas_id": "2", "course_id": "1", "lock_days": "7"},
                {"assignment_id": "10", "student_canvas_id": "1", "course_id": "1", "lock_days": "7"}]
        e = {"assignment_id": "10", "course_id": "1", "removed": ["2"], "added": [], "status": "applied", "when": 200}
        left = audit.apply_log_to_rows(rows, [e], 100, 7)                              # removed after the read: gone from the preview
        self.assertEqual([r["student_canvas_id"] for r in left], ["1"])
        self.assertEqual(len(audit.apply_log_to_rows(rows, [e], 300, 7)), 2)           # the read is newer: already reflected in it
        undone = dict(e, status="undone", undone_at=250, when=50)
        back = audit.apply_log_to_rows([rows[1]], [undone], 100, 7)                    # removed before the read, put back after it
        self.assertEqual(sorted(r["student_canvas_id"] for r in back), ["1", "2"])

    def test_removed_students_are_not_entitled(self):
        row = lambda aid, sid: {"student_canvas_id": sid, "assignment_id": aid, "course_id": "1", "lock_days": "7", "due_days": "0", "base_due": "", "shared_with": "5"}
        courses = {"1": {"name": "202627-BIOS1 - C", "assignments": [{"id": "10", "title": "A", "due": "2999-01-01T10:00:00Z"}]}}
        enrolled = {"1": [{"id": "1", "name": "A", "number": "91"}, {"id": "2", "name": "B", "number": "92"}]}
        rows = [row("10", "1"), row("10", "2")]
        p = audit.extension_plan_from(rows, courses, enrolled, {}, 7, "2026-12-19T12:00", 3, plans={"2"}, excluded={"2"})
        self.assertEqual(p["entitled"], 1)
        self.assertFalse(any(s["id"] == "2" for s in p["students"]))

    def test_course_year(self):
        self.assertEqual(audit.course_year("202122-PSYC130 - X", ""), 2021)
        self.assertEqual(audit.course_year("Room 202530 booking", "2024-25 Academic Year"), 2024)
        self.assertEqual(audit.course_year("No year here", ""), 0)

    def test_courses_refresh_is_queued_once(self):
        old = dict(audit.COURSES)
        try:
            audit.COURSES.update(list=[], updated=0, refreshing=False)
            self.assertTrue(audit.want_courses())
            self.assertFalse(audit.want_courses())            # already on its way
            audit.COURSES.update(list=[{"id": "1"}], updated=audit.time.time(), refreshing=False)
            self.assertFalse(audit.want_courses())            # fresh enough
            self.assertTrue(audit.want_courses(force=True))   # unless asked
        finally:
            audit.COURSES.update(old)

    def test_reader_refuses_api(self):
        rd = audit.Reader(page=None, base="https://c.example")
        with self.assertRaises(ValueError):
            rd.get("/api/v1/courses")


if __name__ == "__main__":
    unittest.main()
