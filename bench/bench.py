#!/usr/bin/env python3
"""Benchmark of seeded Odoo bugs. `validate` checks the cases themselves, without any LLM."""
import argparse
import ast
import os
import re
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import tomllib
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

BENCH = Path(__file__).resolve().parent
CLEAN_RUNS = 3
TIMEOUT = 900
RECORD = re.compile(r"^(?=\d{4}-\d\d-\d\d \d\d:\d\d:\d\d,\d+ )", re.M)
STARTED = re.compile(r": Starting (\w+\.\w+) \.\.\.")
SKIPPED = re.compile(r": skipped (.+?) : ")
FINISHED = re.compile(r": \d+ failed, \d+ error\(s\) of (\d+) tests when loading database")
BROKEN = re.compile(r": (FAIL|ERROR): (?:Subtest )?(.+)")


@dataclass
class Result:
    returncode: int
    started: list = field(default_factory=list)
    skipped: list = field(default_factory=list)
    failed: dict = field(default_factory=dict)
    errors: dict = field(default_factory=dict)
    finished: int | None = None  # number of tests in Odoo's final summary


def parse_log(log, returncode):
    result = Result(returncode)
    for record in RECORD.split(log):
        head = record.split("\n", 1)[0]
        if match := STARTED.search(head):
            result.started.append(match[1])
        elif match := SKIPPED.search(head):
            result.skipped.append(match[1])
        elif match := FINISHED.search(head):
            result.finished = int(match[1])
        elif match := BROKEN.search(head):
            name = re.match(r"\w+\.\w+", match[2])
            broken = result.failed if match[1] == "FAIL" else result.errors
            key = name[0] if name else match[2]
            # Keep only the message: the traceback also quotes the source of the assertion.
            broken[key] = broken.get(key, "") + "".join(
                record.split("\nAssertionError: ")[1:])
    return result


def judge(result, expected_ids, fails):
    """Return what differs from: every expected test ran, exactly `fails` failed, by assertion."""
    if not result.started:
        return ["no test ran: install failed or the tests were not loaded"]
    problems = []
    # Odoo reports success when 0 tests ran, so compare the ids instead of trusting the exit code.
    if sorted(result.started) != sorted(expected_ids):
        problems.append(f"tests run {sorted(result.started)}, expected {sorted(expected_ids)}")
    if result.finished != len(expected_ids):
        problems.append(f"Odoo's final summary counts {result.finished} tests: the run did not end normally")
    if result.skipped:
        problems.append(f"skipped {result.skipped}")
    if result.errors:
        problems.append(f"errors, not assertion failures: {sorted(result.errors)}")
    if set(result.failed) != set(fails):
        problems.append(f"failed {sorted(result.failed)}, expected {sorted(fails)}")
    for test, signal in fails.items():
        if test in result.failed and signal not in result.failed[test]:
            problems.append(f"{test} failed without the text {signal!r}")
    # Odoo exits with 1 on failed tests; anything else means it was killed or crashed.
    if result.returncode != (1 if fails else 0):
        problems.append(f"unexpected Odoo exit code {result.returncode}")
    return problems


def find_test_ids(paths):
    # shortcut: test methods inherited from a base class are not seen, resolve bases if a case needs them
    return [
        f"{cls.name}.{item.name}"
        for path in paths
        for cls in ast.parse(path.read_text()).body if isinstance(cls, ast.ClassDef)
        for item in cls.body if isinstance(item, ast.FunctionDef) and item.name.startswith("test_")
    ]


def assemble(addons, module, patches, hidden):
    """Copy the correct module, apply the patches in order, then install the trusted tests."""
    source, target = BENCH / "addons" / module, addons / module
    ignore = shutil.ignore_patterns("__pycache__")
    shutil.copytree(source, target, ignore=ignore)
    # Inside another repository, `git apply` skips paths silently instead of failing.
    env = {**os.environ, "GIT_CEILING_DIRECTORIES": str(addons.parent)}
    for patch in patches:
        subprocess.run(["git", "apply", str(patch)], cwd=addons, env=env, check=True,
                       capture_output=True, text=True)
    shutil.rmtree(target / "tests")
    shutil.copytree(source / "tests", target / "tests", ignore=ignore)
    with (target / "tests" / "__init__.py").open("a") as init:
        for path in hidden:
            shutil.copy(path, target / "tests")
            init.write(f"from . import {path.stem}\n")


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


class Runner:
    def __init__(self, odoo, workdir):
        self.odoo, self.workdir = odoo, workdir
        self.prefix = f"bench_{secrets.token_hex(4)}"
        self.created = []
        self.create_lock = threading.Lock()

    def create_db(self, db, template):
        with self.create_lock:
            subprocess.run(["createdb", "-E", "UTF8", "-T", template, db], check=True)
            self.created.append(db)

    def drop_created(self):
        left = [
            db for db in self.created
            if subprocess.run(["dropdb", "--if-exists", "--force", db]).returncode
        ]
        if left:
            raise RuntimeError(f"databases not dropped: {left}")

    def run_odoo(self, db, *args):
        # Odoo opens its HTTP port whenever tests run, even with --no-http.
        command = [
            *self.odoo, "-d", db, "--stop-after-init", "--max-cron-threads=0",
            "--http-interface=127.0.0.1", f"--http-port={free_port()}",
            f"--data-dir={self.workdir / 'data' / db}", *args,
        ]
        done = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                              text=True, errors="replace", timeout=TIMEOUT)
        return done.returncode, done.stdout

    def make_template(self, module):
        """Install the dependencies once; each run then gets its own copy of this database."""
        manifest = ast.literal_eval((BENCH / "addons" / module / "__manifest__.py").read_text())
        db = f"{self.prefix}_{module}"
        self.create_db(db, "template0")
        code, log = self.run_odoo(db, "-i", ",".join(manifest["depends"]))
        if code:
            raise RuntimeError(f"cannot install the dependencies of {module}:\n{log[-3000:]}")

    def run_tests(self, name, module, patches, hidden):
        db = f"{self.prefix}_{name}".lower()
        addons = self.workdir / name / "addons"
        addons.mkdir(parents=True)
        assemble(addons, module, patches, hidden)
        self.create_db(db, f"{self.prefix}_{module}")
        code, log = self.run_odoo(
            db, f"--addons-path={addons}", "-i", module, "--test-tags", f"/{module}")
        return parse_log(log, code), log


def plan_case(path):
    """Return (run name, patches, tests that must fail) for every check of one case."""
    config = tomllib.loads((path / "case.toml").read_text())
    bug = path / "bug.patch"
    runs = [(f"{path.name}_clean{n}", [], {}) for n in range(1, CLEAN_RUNS + 1)]
    runs.append((f"{path.name}_bug", [bug], config["bug"]["fails"]))
    wrong = {p.stem: p for p in sorted((path / "wrong").glob("*.patch"))}
    if not wrong or set(wrong) != set(config.get("wrong", {})):
        raise ValueError(f"{path.name}: wrong/*.patch and [wrong.*] in case.toml must match")
    for stem, patch in wrong.items():
        runs.append((f"{path.name}_wrong_{stem}", [bug, patch], config["wrong"][stem]["fails"]))
    for patch in sorted((path / "alt").glob("*.patch")):
        runs.append((f"{path.name}_alt_{patch.stem}", [bug, patch], {}))

    hidden = sorted((path / "hidden").glob("test_*.py"))
    hidden_ids = set(find_test_ids(hidden))
    for name, patches, fails in runs:
        if patches and "_alt_" not in name and not (fails and set(fails) <= hidden_ids):
            raise ValueError(f"{name}: `fails` must name at least one hidden test and nothing else")
    return config["module"], hidden, runs


def validate(args):
    cases = [BENCH / "cases" / c for c in args.cases] or sorted((BENCH / "cases").iterdir())
    plans = [plan_case(case) for case in cases]
    broken = 0
    with tempfile.TemporaryDirectory(prefix="bench_") as tmp:
        runner = Runner(args.odoo.split(), Path(tmp))
        modules = sorted({module for module, _, _ in plans})
        try:
            for module in modules:
                runner.make_template(module)
            with ThreadPoolExecutor(args.jobs) as pool:
                jobs = []
                for module, hidden, runs in plans:
                    base_tests = sorted((BENCH / "addons" / module / "tests").glob("test_*.py"))
                    ids = find_test_ids([*base_tests, *hidden])
                    for name, patches, fails in runs:
                        job = pool.submit(runner.run_tests, name, module, patches, hidden)
                        jobs.append((name, ids, fails, job))
                for name, ids, fails, job in jobs:
                    result, log = job.result()
                    problems = judge(result, ids, fails)
                    broken += bool(problems)
                    print(f"{'BAD' if problems else 'ok ':3} {name}", flush=True)
                    for problem in problems:
                        print(f"      {problem}")
                    if problems and args.verbose:
                        print(log)
        finally:
            runner.drop_created()
    print(f"{broken} bad run(s)" if broken else "all cases valid")
    return 1 if broken else 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    check = commands.add_parser("validate", help="check that every case catches what it claims to")
    check.add_argument("cases", nargs="*", help="case ids, default all")
    check.add_argument("--odoo", default="odoo", help="command that starts Odoo 19")
    check.add_argument("--jobs", type=int, default=2, help="Odoo processes at the same time")
    check.add_argument("-v", "--verbose", action="store_true", help="print the log of bad runs")
    return validate(parser.parse_args())


if __name__ == "__main__":
    sys.exit(main())
