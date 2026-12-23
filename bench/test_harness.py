import argparse
import io
import subprocess
import tarfile
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as Obj
from unittest import mock

import harness
from grading import Result

PRICE = {"input": 2.0, "cache_write": 2.5, "cache_read": 0.1, "output": 10.0}


def reply(stop, *commands, output=1000):
    return Obj(
        stop_reason=stop,
        content=[Obj(type="tool_use", id=f"t{n}", input=i) for n, i in enumerate(commands)],
        usage=Obj(input_tokens=1000, cache_creation_input_tokens=None, cache_read_input_tokens=10_000,
                  output_tokens=output),
        model_dump=lambda mode: {})


class TestSolve(unittest.TestCase):
    def solve(self, *replies, **limits):
        self.client, self.sandbox, self.verdict = mock.Mock(), mock.Mock(), {}
        self.client.messages.create.side_effect = replies
        self.sandbox.run.return_value = (0, "out")
        args = argparse.Namespace(**{"model": "m", "effort": "low", "max_steps": 5, "max_minutes": 5,
                                     "max_usd": 1.0, **limits})
        return harness.solve(self.client, self.sandbox, "p", "s", args, PRICE, lambda entry: None, self.verdict)

    def test_finishes_and_adds_up_the_cost(self):
        self.assertEqual(self.solve(reply("tool_use", {"command": "ls"}), reply("end_turn")), "done")
        self.sandbox.run.assert_called_once_with("ls")
        self.assertEqual(self.verdict["steps"], 2)
        self.assertEqual(self.verdict["usd"], 0.026)  # 2 x (1000 x 2 + 10000 x 0.1 + 1000 x 10) / 1M

    def test_every_tool_call_gets_a_result_in_one_message(self):
        self.solve(reply("tool_use", {"command": "a"}, {"wrong": 1}), reply("end_turn"))
        results = self.client.messages.create.call_args.kwargs["messages"][2]["content"]
        self.assertEqual([(r["tool_use_id"], r["is_error"]) for r in results], [("t0", False), ("t1", True)])

    def test_limits(self):
        call = reply("tool_use", {"command": "ls"})
        self.assertEqual(self.solve(call, call, max_steps=2), "max_steps")
        self.assertEqual(self.solve(call, max_usd=0.01), "max_usd")
        self.sandbox.run.assert_not_called()
        self.assertEqual(self.solve(call, max_minutes=0), "max_minutes")

    def test_refusal_or_cut_answer_is_not_done(self):
        self.assertEqual(self.solve(reply("refusal")), "refusal")
        self.assertEqual(self.solve(reply("max_tokens", {"command": "ls"})), "max_tokens")
        self.sandbox.run.assert_not_called()


class TestSubmission(unittest.TestCase):
    def pull(self, *members):
        archive = io.BytesIO()
        with tarfile.open(fileobj=archive, mode="w") as tar:
            for name, kind in members:
                info = tarfile.TarInfo(name)
                info.type, info.linkname = kind, "/etc/passwd"
                tar.addfile(info)
        done = subprocess.CompletedProcess([], 0, stdout=archive.getvalue())
        with tempfile.TemporaryDirectory() as tmp, mock.patch("harness.subprocess.run", return_value=done):
            harness.Sandbox(Path("m")).pull("m", Path(tmp))

    def test_plain_module_is_accepted(self):
        self.pull(("m/__manifest__.py", tarfile.REGTYPE))

    def test_links_and_outside_paths_are_rejected(self):
        for member in [("m/x", tarfile.SYMTYPE), ("m/x", tarfile.LNKTYPE), ("../x", tarfile.REGTYPE)]:
            with self.subTest(member), self.assertRaises(harness.BadSubmission):
                self.pull(("m/__manifest__.py", tarfile.REGTYPE), member)

    def test_missing_module_is_rejected(self):
        with self.assertRaises(harness.BadSubmission):
            self.pull()

    def test_touching_the_test_framework_is_rejected(self):
        with self.assertRaises(harness.BadSubmission):
            harness.check_diff("+from odoo.tests import common\n")
        harness.check_diff("-import unittest\n+x = 1\n")


class TestResults(unittest.TestCase):
    def test_classify(self):
        ran = {"started": ["R.test_r", "H.test_h"]}
        for result, expected in [
            (Result(1), "install"),
            (Result(1, **ran, failed={"H.test_h": ""}), "wrong_fix"),
            (Result(1, **ran, failed={"H.test_h": "", "R.test_r": ""}), "regression"),
            (Result(-9, **ran), "incomplete"),
        ]:
            self.assertEqual(harness.classify(result, ["R.test_r"]), expected)

    def test_report_keeps_infra_apart_and_counts_failed_runs_in_the_cost(self):
        base = {"case": "D1", "model": "m", "effort": "low", "arm": "A", "steps": 4, "usd": 0.1}
        report = harness.make_report([
            {**base, "status": "pass"}, {**base, "status": "wrong_fix"},
            {"case": "D1", "model": "m", "effort": "low", "arm": "A", "status": "infra"}])
        self.assertIn("| m | low | A | 2 | 50% | 4.0 | 0.100 | 0.200 | 1 |", report)
        self.assertIn("| D1 | m | low | A | 1/2 | wrong_fix 1 |", report)

    def test_shorten_keeps_both_ends(self):
        text = harness.shorten("a" * 50 + "b" * 50, limit=30)
        self.assertTrue(text.startswith("a") and text.endswith("b") and "70 characters cut" in text)


if __name__ == "__main__":
    unittest.main()
