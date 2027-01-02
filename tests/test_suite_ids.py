#!/usr/bin/env python3
"""Run me when: I changed lib/suite_ids.py or tests/fixtures/suite_ids.
Tests the test-ID readers and the exact comparison. Needs only python3.
Each failure case has a clean control, so that a broken parser cannot count as a detected difference."""
import pathlib
import subprocess
import sys
import tempfile
import unittest

HERE = pathlib.Path(__file__).resolve().parent.parent
TOOL = HERE / "lib" / "suite_ids.py"
FIX = HERE / "tests" / "fixtures" / "suite_ids"


def run(*args):
    proc = subprocess.run([sys.executable, "-I", str(TOOL), *map(str, args)],
                          capture_output=True, text=True, check=False)
    return proc.returncode, proc.stdout, proc.stderr


class Base(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = pathlib.Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)

    def write(self, name, text):
        path = self.tmp / name
        path.write_text(text, encoding="utf-8")
        return path

    def collect(self, fmt, source, name="list.tsv"):
        out = self.tmp / name
        code, stdout, stderr = run("collect", fmt, source, "--out", out)
        self.assertEqual(code, 0, stderr)
        return out, stdout


class CollectTests(Base):
    def test_unittest_verbose(self):
        out, summary = self.collect("unittest-verbose", FIX / "unittest-verbose.txt")
        rows = out.read_text(encoding="utf-8").splitlines()
        self.assertEqual(rows, [
            "pass\tsample_mod.Sample.test_doc",
            "error\tsample_mod.Sample.test_error",
            "fail\tsample_mod.Sample.test_fail",
            "pass\tsample_mod.Sample.test_pass",
            "skip\tsample_mod.Sample.test_skip",
            "fail\tsample_mod.Sample.test_sub (i=1)",
        ])
        self.assertIn("total=6 pass=2 fail=2 error=1 skip=1 duplicates=0 sha256=", summary)

    def test_unittest_old_format(self):
        log = self.write("old.log", "test_a (pkg.Case) ... ok\ntest_b (pkg.Case) ... skipped 'x'\n"
                                    "\n" + "-" * 70 + "\nRan 2 tests in 0.001s\n\nOK (skipped=1)\n")
        out, _ = self.collect("unittest-verbose", log)
        self.assertEqual(out.read_text(encoding="utf-8"), "pass\tpkg.Case.test_a\nskip\tpkg.Case.test_b\n")

    def test_unittest_unfinished_test_is_error(self):
        log = self.write("cut.log", "test_a (pkg.Case.test_a) ... ok\ntest_b (pkg.Case.test_b) ... \n"
                                    "\nRan 2 tests in 0.001s\n\nFAILED (errors=1)\n")
        out, _ = self.collect("unittest-verbose", log)
        self.assertIn("error\tpkg.Case.test_b", out.read_text(encoding="utf-8"))

    def test_junit_two_tools(self):
        out, summary = self.collect("junit", FIX / "junit" / "*.xml")
        rows = out.read_text(encoding="utf-8").splitlines()
        self.assertIn("pass\ttests.test_math.test_add[1-2-3]", rows)
        self.assertIn("pass\ttests.test_math.test_add[2-2-4]", rows)
        self.assertIn("fail\ttests.test_math.test_div", rows)
        self.assertIn("skip\ttests.test_math.test_later", rows)
        self.assertIn("error\tcom.example.WidgetTest.crashes", rows)
        self.assertIn("pass\tcom.example.WidgetTest.parses[0]", rows)
        self.assertIn("total=8 pass=5 fail=1 error=1 skip=1 duplicates=0", summary)

    def test_lines(self):
        out, summary = self.collect("lines", FIX / "sample.lines")
        self.assertEqual(len(out.read_text(encoding="utf-8").splitlines()), 5)
        self.assertIn("total=5 pass=3 fail=1 error=0 skip=1 duplicates=0", summary)

    def test_digest_is_stable_and_changes_with_content(self):
        _, first = self.collect("lines", FIX / "sample.lines")
        _, second = self.collect("lines", FIX / "sample.lines", "again.tsv")
        self.assertEqual(first, second)
        other = self.write("other.lines", "pass\tsuite.alpha\n")
        _, third = self.collect("lines", other, "other.tsv")
        self.assertNotEqual(first.split("sha256=")[1], third.split("sha256=")[1])

    def test_duplicates_are_counted_and_kept(self):
        src = self.write("dup.lines", "pass\ta\npass\ta\nfail\tb\n")
        out, summary = self.collect("lines", src)
        self.assertIn("total=3", summary)
        self.assertIn("duplicates=1", summary)
        self.assertEqual(out.read_text(encoding="utf-8").count("\ta\n"), 2)

    def test_unreadable_or_empty_reports_exit_2(self):
        empty_log = self.write("empty.log", "no tests here\n")
        empty_xml = self.write("empty.xml", '<testsuite name="x"></testsuite>')
        bad_xml = self.write("bad.xml", "<testsuite")
        bad_lines = self.write("bad.lines", "maybe\tx\n")
        evil = self.write("evil.xml", '<!DOCTYPE a [<!ENTITY e "x">]><testsuite><testcase name="&e;"/></testsuite>')
        cases = [
            ("unittest-verbose", empty_log),
            ("unittest-verbose", self.tmp / "missing.log"),
            ("junit", empty_xml),
            ("junit", bad_xml),
            ("junit", self.tmp / "nothing*.xml"),
            ("junit", evil),
            ("lines", bad_lines),
            ("lines", self.write("empty.lines", "")),
        ]
        for fmt, src in cases:
            with self.subTest(fmt=fmt, src=src.name):
                code, _, stderr = run("collect", fmt, src)
                self.assertEqual(code, 2)
                self.assertIn("error:", stderr)
        # Clean control: a good report of each format exits 0.
        self.assertEqual(run("collect", "unittest-verbose", FIX / "unittest-verbose.txt")[0], 0)
        self.assertEqual(run("collect", "junit", FIX / "junit" / "pytest.xml")[0], 0)
        self.assertEqual(run("collect", "lines", FIX / "sample.lines")[0], 0)


PREFIX = "inventory does not match the suite summary:"


class PytestVerboseTests(Base):
    """`pytest -v` rows must match the final summary line of pytest."""

    def test_clean_log(self):
        out, summary = self.collect("pytest-verbose", FIX / "pytest-verbose-clean.txt")
        rows = out.read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(rows), 11)
        for row in ("pass\ttests/test_sample.py::test_add[1-2-3]", "pass\ttests/test_sample.py::test_add[2-2-4]",
                    "fail\ttests/test_sample.py::test_fail", "skip\ttests/test_sample.py::test_skip",
                    "skip\ttests/test_sample.py::test_xfail", "pass\ttests/test_sample.py::TestBox::test_open",
                    "error\ttests/test_setup.py::test_needs_fixture"):
            self.assertIn(row, rows)
        # A teardown error is a second row of the same test, and the short summary adds no row.
        self.assertIn("pass\ttests/test_setup.py::test_teardown_breaks", rows)
        self.assertIn("error\ttests/test_setup.py::test_teardown_breaks", rows)
        self.assertIn("total=11 pass=6 fail=1 error=2 skip=2 duplicates=1 sha256=", summary)

    def test_logger_lines_between_results_are_ignored(self):
        out, summary = self.collect("pytest-verbose", FIX / "pytest-verbose-logs.txt")
        self.assertIn("total=3 pass=2 fail=1 error=0 skip=0", summary)
        self.assertNotIn("INFO", out.read_text(encoding="utf-8"))

    def test_xdist_lines(self):
        log = self.write("x.log", "[gw0] [ 50%] PASSED tests/t.py::test_a\n[gw1] [100%] FAILED tests/t.py::test_b\n"
                                  "=== 1 failed, 1 passed in 0.1s ===\n")
        out, _ = self.collect("pytest-verbose", log)
        self.assertEqual(out.read_text(encoding="utf-8"), "pass\ttests/t.py::test_a\nfail\ttests/t.py::test_b\n")

    def test_xpass_is_pass_unless_the_summary_counts_it_as_failed(self):
        row = "tests/t.py::test_a XPASS                                  [100%]\n"
        out, _ = self.collect("pytest-verbose", self.write("a.log", row + "=== 1 xpassed in 0.1s ===\n"))
        self.assertEqual(out.read_text(encoding="utf-8"), "pass\ttests/t.py::test_a\n")
        out, _ = self.collect("pytest-verbose", self.write("b.log", row + "=== 1 failed in 0.1s ===\n"))
        self.assertEqual(out.read_text(encoding="utf-8"), "fail\ttests/t.py::test_a\n")

    def test_other_summary_words_are_not_counted(self):
        log = self.write("w.log", "tests/t.py::test_a PASSED [100%]\n=== 1 passed, 2 deselected, 3 warnings in 0.1s ===\n")
        self.collect("pytest-verbose", log)

    def fail_case(self, source):
        out = self.tmp / "never.tsv"
        code, stdout, stderr = run("collect", "pytest-verbose", source, "--out", out)
        self.assertEqual(code, 2, stderr)
        self.assertEqual(stdout, "")
        self.assertEqual(len(stderr.strip().splitlines()), 1, stderr)
        self.assertFalse(out.exists())
        return stderr

    def test_summary_that_disagrees(self):
        stderr = self.fail_case(FIX / "pytest-verbose-mismatch.txt")
        self.assertTrue(stderr.startswith(PREFIX), stderr)
        self.assertIn("passed parsed 2, summary 3", stderr)

    def test_no_summary(self):
        stderr = self.fail_case(FIX / "pytest-verbose-nosummary.txt")
        self.assertTrue(stderr.startswith(PREFIX), stderr)

    def test_two_summaries(self):
        text = (FIX / "pytest-verbose-logs.txt").read_text(encoding="utf-8")
        stderr = self.fail_case(self.write("two.txt", text + text))
        self.assertTrue(stderr.startswith(PREFIX), stderr)

    def test_quiet_output_has_no_rows(self):
        stderr = self.fail_case(FIX / "pytest-quiet.txt")
        self.assertIn("no test", stderr)


class CommandTests(Base):
    def source(self, *outputs):
        log = self.tmp / "level.log"
        ends = []
        with log.open("wb") as handle:
            for data in outputs:
                handle.write(data.encode("utf-8"))
                ends.append(handle.tell())
        return log, ",".join(map(str, ends))

    def test_driver_collects_both_commands_and_keeps_duplicates(self):
        sys.path.insert(0, str(HERE / "lib"))
        try:
            import usage
        finally:
            sys.path.pop(0)
        self.write("test_one.py", "import unittest\nclass Case(unittest.TestCase):\n    def test_ok(self): pass\n")
        run_suite = f'"{sys.executable}" -m unittest -v test_one'
        log, store = self.tmp / "commands.log", self.tmp / "ids.tsv"
        ends = []
        commands, result = usage.run_commands(str(self.tmp), log,
                                              ["echo ready", run_suite, run_suite, "echo done"],
                                              "bash", 1, ends=ends)
        self.assertEqual(result, "pass", log.read_text())
        self.assertEqual(len(ends), len(commands))
        self.assertEqual(ends[-1], log.stat().st_size)
        ids, reason = usage.collect_ids(str(self.tmp), "unittest-verbose", log, store, ends=ends)
        self.assertEqual(reason, "")
        self.assertEqual((ids["passed"], ids["duplicate"]), (2, 1))
        self.assertEqual(store.read_text().splitlines(), ["pass\ttest_one.Case.test_ok"] * 2)

    def test_boundaries_use_bytes_and_require_every_result(self):
        report = (FIX / "unittest-verbose-clean.txt").read_text(encoding="utf-8")
        test = "$ python -m unittest -v\n" + report
        path, ends = self.source("$ echo ready\n✓\n", test, "$ echo done\ndone\n")
        code, stdout, stderr = run("collect", "unittest-verbose", path, "--command-ends", ends)
        self.assertEqual(code, 0, stderr)
        self.assertIn("total=4 pass=3", stdout)
        for bad in ("", "0", "x", "4,2", ends.split(",")[0], ends + ",999999999999"):
            with self.subTest(ends=bad):
                self.assertEqual(run("collect", "unittest-verbose", path, "--command-ends", bad)[0], 2)

    def test_two_counts_cannot_cancel_each_other_or_fake_a_boundary(self):
        text = (FIX / "unittest-verbose-clean.txt").read_text(encoding="utf-8")
        report = "$ python -m unittest -v\n" + text
        for blocks in ((report.replace("4 tests", "3 tests"), report.replace("4 tests", "5 tests")),
                       (report, report.split("Ran ")[0]), (report, "$ python -m unittest -v\n"),
                       (report, "$ script\nRan 3 tests in 1s\nOK\n"), (report + report,)):
            with self.subTest(outputs=len(blocks)):
                path, ends = self.source(*blocks)
                out = self.tmp / "broken.tsv"
                code, stdout, stderr = run("collect", "unittest-verbose", path, "--command-ends", ends,
                                           "--out", out)
                self.assertEqual(code, 2, stderr)
                self.assertIn(PREFIX, stderr)
                self.assertEqual(stdout, "")
                self.assertFalse(out.exists())

    def test_slow_async_task_needs_a_real_status(self):
        text = (FIX / "unittest-verbose-clean.txt").read_text(encoding="utf-8")
        message = "Executing <Task finished name='Task-2' coro=<Case.test_one() done> result=None> took 0.234 seconds\n"
        source = self.write("async.txt", text.replace(" ... ok", " ... " + message * 2 + "ok"))
        out, summary = self.collect("unittest-verbose", source)
        self.assertIn("total=4 pass=3 fail=0 error=0 skip=1", summary)
        self.assertIn("pass\t__main__.Sample.test_pass", out.read_text(encoding="utf-8"))
        for end in ("", "noise\nok\n", "test_other (Sample) ... ok\n"):
            with self.subTest(end=end):
                bad = text.replace(" ... ok\n", " ... " + message + end, 1)
                self.assertEqual(run("collect", "unittest-verbose", self.write("bad.txt", bad))[0], 2)


class SummaryTests(Base):
    """The inventory of a verbose unittest report must match the summary of the suite."""

    def fail_case(self, source):
        out = self.tmp / "never.tsv"
        code, stdout, stderr = run("collect", "unittest-verbose", source, "--out", out)
        self.assertEqual(code, 2, stderr)
        self.assertEqual(stdout, "")
        self.assertEqual(len(stderr.strip().splitlines()), 1, stderr)
        self.assertTrue(stderr.startswith(PREFIX), stderr)
        self.assertFalse(out.exists(), "no list file on a mismatch")
        return stderr

    def test_clean_control_passes(self):
        out, summary = self.collect("unittest-verbose", FIX / "unittest-verbose-clean.txt")
        self.assertIn("total=4 pass=3 fail=0 error=0 skip=1", summary)
        self.assertEqual(out.read_text(encoding="utf-8").count("\n"), 4)

    def test_real_run_with_all_statuses_and_subtests_matches(self):
        # Control for the log case: the same real run, with the log text removed.
        text = (FIX / "unittest-verbose-logs.txt").read_text(encoding="utf-8")
        text = text.replace("application log line before the result\n", "")
        text = text.replace("WARNING:app:worker started\n", "")
        self.assertNotIn("application log", text)
        out, summary = self.collect("unittest-verbose", self.write("nolog.txt", text))
        # 9 tests; test_sub is one test and two failing subtest rows.
        self.assertIn("total=10 pass=4 fail=4 error=1 skip=1", summary)
        self.assertIn("fail\t__main__.Sample.test_sub (i=2)", out.read_text(encoding="utf-8"))

    def test_log_lines_between_id_and_result_are_detected(self):
        stderr = self.fail_case(FIX / "unittest-verbose-logs.txt")
        self.assertIn("tests parsed 7, summary 9", stderr)

    def test_log_line_that_turns_a_result_into_an_error_is_detected(self):
        text = (FIX / "unittest-verbose-clean.txt").read_text(encoding="utf-8")
        self.collect("unittest-verbose", self.write("ok.txt", text))  # control
        bad = text.replace("test_pass (__main__.Sample.test_pass) ... ok\n",
                           "test_pass (__main__.Sample.test_pass) ... \nlog line\nok\n")
        stderr = self.fail_case(self.write("bad.txt", bad))
        self.assertIn("errors parsed 1, summary 0", stderr)

    def test_missing_summary_is_detected(self):
        stderr = self.fail_case(FIX / "unittest-verbose-cut.txt")
        self.assertIn("Ran N tests", stderr)

    def test_two_summaries_are_detected(self):
        text = (FIX / "unittest-verbose-clean.txt").read_text(encoding="utf-8")
        stderr = self.fail_case(self.write("two.txt", text + text))
        self.assertIn("2 `Ran N tests`", stderr)

    def test_summary_without_verdict_is_detected(self):
        text = (FIX / "unittest-verbose-clean.txt").read_text(encoding="utf-8")
        self.fail_case(self.write("noverdict.txt", text.replace("OK (skipped=1)\n", "")))

    def test_each_count_is_checked(self):
        text = (FIX / "unittest-verbose-clean.txt").read_text(encoding="utf-8")
        for old, new, word in (("OK (skipped=1)", "OK", "skipped parsed 1, summary 0"),
                               ("OK (skipped=1)", "FAILED (failures=1, skipped=1)", "failures parsed 0, summary 1"),
                               ("Ran 4 tests", "Ran 5 tests", "tests parsed 4, summary 5")):
            with self.subTest(word=word):
                self.assertIn(word, self.fail_case(self.write("count.txt", text.replace(old, new))))

    def test_junit_and_lines_do_not_read_a_summary(self):
        self.assertEqual(run("collect", "junit", FIX / "junit" / "*.xml")[0], 0)
        self.assertEqual(run("collect", "lines", FIX / "sample.lines")[0], 0)


class CompareTests(Base):
    BASE = "pass\ta\npass\tb\nfail\tc\nskip\td\n"

    def compare(self, before, after, *extra):
        b = self.write("before.tsv", before)
        a = self.write("after.tsv", after)
        return run("compare", b, a, *extra)

    def test_control_equal_lists(self):
        code, out, _ = self.compare(self.BASE, self.BASE)
        self.assertEqual(code, 0)
        self.assertIn("equal", out)

    def test_missing_id_fails(self):
        code, out, _ = self.compare(self.BASE, "pass\ta\nfail\tc\nskip\td\n")
        self.assertEqual(code, 1)
        self.assertIn("MISSING b", out)

    def test_new_duplicate_fails(self):
        code, out, _ = self.compare(self.BASE, self.BASE + "pass\ta\n")
        self.assertEqual(code, 1)
        self.assertIn("DUPLICATE a", out)

    def test_old_duplicate_is_not_new(self):
        both = self.BASE + "pass\ta\n"
        self.assertEqual(self.compare(both, both)[0], 0)

    def test_pass_to_skip_fails(self):
        code, out, _ = self.compare(self.BASE, "skip\ta\npass\tb\nfail\tc\nskip\td\n")
        self.assertEqual(code, 1)
        self.assertIn("SKIPPED a", out)

    def test_skip_to_skip_and_fail_to_pass_do_not_fail(self):
        code, _, _ = self.compare(self.BASE, "pass\ta\npass\tb\npass\tc\nskip\td\n")
        self.assertEqual(code, 0)

    def test_new_id_is_printed_and_passes(self):
        code, out, _ = self.compare(self.BASE, self.BASE + "pass\tnew\n")
        self.assertEqual(code, 0)
        self.assertIn("NEW new", out)

    def test_retired_id_with_owner_in_after(self):
        retired = self.write("retired.tsv", "id\towner_id\treason\nb\ta\tmerged into a\n")
        after = "pass\ta\nfail\tc\nskip\td\n"
        code, _, _ = self.compare(self.BASE, after, "--retired", retired)
        self.assertEqual(code, 0)
        # Control: without the file the same lists fail.
        self.assertEqual(self.compare(self.BASE, after)[0], 1)

    def test_retired_id_with_owner_missing_fails(self):
        retired = self.write("retired.tsv", "b\tgone\tmerged\n")
        code, out, _ = self.compare(self.BASE, "pass\ta\nfail\tc\nskip\td\n", "--retired", retired)
        self.assertEqual(code, 1)
        self.assertIn("MISSING b", out)

    def test_retired_does_not_hide_other_missing_ids(self):
        retired = self.write("retired.tsv", "b\ta\tmerged\n")
        code, out, _ = self.compare(self.BASE, "pass\ta\nskip\td\n", "--retired", retired)
        self.assertEqual(code, 1)
        self.assertIn("MISSING c", out)
        self.assertNotIn("MISSING b", out)

    def test_bad_retired_file_exit_2(self):
        retired = self.write("retired.tsv", "b\tonly-two\n")
        self.assertEqual(self.compare(self.BASE, self.BASE, "--retired", retired)[0], 2)

    def test_empty_report_is_never_equal(self):
        for before, after in (("", self.BASE), (self.BASE, ""), ("", "")):
            with self.subTest(before=bool(before), after=bool(after)):
                self.assertEqual(self.compare(before, after)[0], 2)
        self.assertEqual(self.compare(self.BASE, self.BASE)[0], 0)  # control

    def test_unreadable_list_exit_2(self):
        code, _, _ = run("compare", self.tmp / "none.tsv", self.write("a.tsv", self.BASE))
        self.assertEqual(code, 2)

    def test_end_to_end_with_real_log(self):
        before, _ = self.collect("unittest-verbose", FIX / "unittest-verbose.txt", "before.tsv")
        self.assertEqual(run("compare", before, before)[0], 0)
        text = before.read_text(encoding="utf-8").replace("pass\tsample_mod.Sample.test_pass",
                                                          "skip\tsample_mod.Sample.test_pass")
        after = self.write("after.tsv", text)
        code, out, _ = run("compare", before, after)
        self.assertEqual(code, 1)
        self.assertIn("SKIPPED sample_mod.Sample.test_pass", out)


class LocalsAndFixtureRecordTests(Base):
    """Generated classes (`<locals>`) and class or module fixture records are read exactly."""

    def rows(self, name):
        out, summary = self.collect("unittest-verbose", FIX / name)
        return out.read_text(encoding="utf-8").splitlines(), summary

    def test_control_without_locals_or_fixture_records(self):
        rows, summary = self.rows("unittest-locals-control.txt")
        self.assertEqual(rows, ["pass\ttest_ctl.Plain.test_plain", "skip\ttest_ctl.SkipDeco.test_a"])
        self.assertIn("total=2 pass=1 fail=0 error=0 skip=1", summary)

    def test_reproduction_reads_locals_test_and_fixture_row(self):
        rows, summary = self.rows("unittest-locals-repro.txt")
        self.assertEqual(len(rows), 4)  # 3 tests and 1 fixture row
        self.assertIn("pass\ttest_repro.make.<locals>.Gen.test_x", rows)
        self.assertIn("skip\ttest_repro.SkipSetup.setUpClass", rows)
        self.assertIn("total=4 pass=2 fail=0 error=0 skip=2", summary)

    def test_locals_with_subtests(self):
        rows, _ = self.rows("unittest-locals-subtests.txt")
        self.assertIn("fail\ttest_subs.make.<locals>.Gen.test_s [bad]", rows)
        self.assertIn("pass\ttest_subs.make.<locals>.Gen.test_t", rows)
        self.assertEqual(len(rows), 2)

    def test_setupclass_error_is_a_row_but_not_a_test(self):
        rows, summary = self.rows("unittest-setupclass-error.txt")
        self.assertIn("error\ttest_errc.B.setUpClass", rows)
        self.assertIn("pass\ttest_errc.C.test_c", rows)
        self.assertIn("total=2 pass=1 fail=0 error=1 skip=0", summary)

    def test_setupmodule_error_is_a_row_but_not_a_test(self):
        rows, _ = self.rows("unittest-setupmodule-error.txt")
        self.assertEqual(rows, ["error\ttest_errs.setUpModule"])

    def test_fixture_record_is_not_counted_as_a_test(self):
        # Mutation: one more fixture record without a change of the summary must fail.
        text = (FIX / "unittest-locals-repro.txt").read_text(encoding="utf-8")
        bad = text.replace("setUpClass (test_repro.SkipSetup) ... skipped 'no backend'\n",
                           "setUpClass (test_repro.SkipSetup) ... skipped 'no backend'\n"
                           "tearDownClass (test_repro.SkipSetup) ... skipped 'again'\n")
        code, _, stderr = run("collect", "unittest-verbose", self.write("bad.txt", bad))
        self.assertEqual(code, 2, stderr)
        self.assertIn("skipped parsed 3, summary 2", stderr)


class FixtureTests(unittest.TestCase):
    def test_no_personal_path_in_fixtures(self):
        for path in FIX.rglob("*"):
            if path.is_file():
                text = path.read_text(encoding="utf-8")
                self.assertNotIn("/home/", text, path.name)
                self.assertNotIn("/Users/", text, path.name)


if __name__ == "__main__":
    unittest.main()
