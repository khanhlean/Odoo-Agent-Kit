import subprocess
import unittest
from pathlib import Path
from unittest import mock

from bench import Runner
from grading import judge, parse_log

LINE = "2026-01-01 00:00:00,000 1 {} db odoo.addons.m.tests.test_m: {}\n"
START_A, START_B = LINE.format("INFO", "Starting T.test_a ..."), LINE.format("INFO", "Starting T.test_b ...")
FAIL_A = LINE.format("ERROR", "FAIL: T.test_a\nTraceback\nAssertionError: 1 != 2 : wrong total")
SUMMARY = LINE.format("INFO", "0 failed, 0 error(s) of 2 tests when loading database 'db'")
IDS = ["T.test_a", "T.test_b"]
FAILS = {"T.test_a": "wrong total"}


class TestJudge(unittest.TestCase):
    def check(self, log, fails, code=0, summary=SUMMARY):
        log += summary
        return judge(parse_log(log, code), IDS, fails)

    def test_expected_outcomes(self):
        self.assertEqual(self.check(START_A + START_B, {}), [])
        self.assertEqual(self.check(START_A + FAIL_A + START_B, FAILS, 1), [])

    def test_no_test_ran_is_bad_even_with_exit_code_zero(self):
        self.assertTrue(self.check("", {}))

    def test_missing_test_is_bad(self):
        self.assertTrue(self.check(START_A, {}))

    def test_skipped_test_is_bad(self):
        self.assertTrue(self.check(START_A + START_B + LINE.format("INFO", "skipped T.test_b : why"), {}))

    def test_undetected_bug_is_bad(self):
        self.assertTrue(self.check(START_A + START_B, FAILS))

    def test_other_failure_text_is_bad(self):
        self.assertTrue(self.check(START_A + FAIL_A + START_B, {"T.test_a": "something else"}, 1))

    def test_subtest_failure_counts_for_its_test(self):
        log = START_A + FAIL_A.replace("FAIL: T.test_a", "FAIL: Subtest T.test_a (n=1)") + START_B
        self.assertEqual(self.check(log, FAILS, 1), [])

    def test_crash_does_not_count_as_failure(self):
        log = START_A + FAIL_A.replace("FAIL:", "ERROR:") + START_B
        self.assertTrue(self.check(log, FAILS, 1))

    def test_class_setup_error_is_bad(self):
        log = START_A + START_B + LINE.format("ERROR", "ERROR: setUpClass (odoo.addons.m.T)\nTraceback")
        self.assertTrue(self.check(log, {}, 1))

    def test_killed_process_is_bad(self):
        self.assertTrue(self.check(START_A + FAIL_A + START_B, FAILS, -9))

    def test_crash_before_the_final_summary_is_bad(self):
        self.assertTrue(self.check(START_A + FAIL_A + START_B, FAILS, 1, summary=""))

    def test_assertion_without_message_is_bad(self):
        log = START_A + LINE.format(
            "ERROR", 'FAIL: T.test_a\nTraceback\n    self.fail("wrong total")\nAssertionError'
        ) + START_B
        self.assertTrue(self.check(log, FAILS, 1))

    def test_text_in_the_traceback_source_does_not_count(self):
        log = START_A + LINE.format(
            "ERROR", 'FAIL: T.test_a\nTraceback\n    self.assertEqual(f(), 1, "wrong total")\nAssertionError: other'
        ) + START_B
        self.assertTrue(self.check(log, FAILS, 1))

    def test_skipped_subtest_is_bad(self):
        log = START_A + START_B + LINE.format("INFO", "skipped Subtest T.test_b (n=1) : why")
        self.assertTrue(self.check(log, {}))


class TestRunner(unittest.TestCase):
    def test_only_databases_it_created_are_dropped(self):
        runner = Runner(["odoo"], Path("unused"))
        with mock.patch("bench.subprocess.run") as run:
            runner.create_db("mine", "template0")
            run.side_effect = subprocess.CalledProcessError(1, "createdb")
            with self.assertRaises(subprocess.CalledProcessError):
                runner.create_db("not_mine", "template0")
            run.reset_mock(side_effect=True)
            run.return_value.returncode = 0
            runner.drop_created()
        self.assertEqual([call.args[0][-1] for call in run.call_args_list], ["mine"])

    def test_failed_drop_does_not_stop_the_others(self):
        runner = Runner(["odoo"], Path("unused"))
        runner.created = ["one", "two"]
        with mock.patch("bench.subprocess.run") as run:
            run.side_effect = [mock.Mock(returncode=1), mock.Mock(returncode=0)]
            with self.assertRaisesRegex(RuntimeError, "one"):
                runner.drop_created()
        self.assertEqual(run.call_count, 2)


if __name__ == "__main__":
    unittest.main()
