#!/usr/bin/env python3
"""Benchmark of seeded Odoo bugs: check the cases, let an AI agent fix them, grade and report."""
import argparse
import ast
import secrets
import socket
import subprocess
import sys
import tempfile
import threading
import tomllib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import harness
from grading import BENCH, assemble, find_test_ids, judge, parse_log

CLEAN_RUNS = 3
TIMEOUT = 900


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
    check.set_defaults(call=validate)
    harness.add_commands(commands)
    args = parser.parse_args()
    return args.call(args)


if __name__ == "__main__":
    sys.exit(main())
