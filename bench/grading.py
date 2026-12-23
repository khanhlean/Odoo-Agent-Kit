"""Shared by `validate` and `run`: build a module tree, read Odoo's test log, judge the outcome."""
import ast
import os
import re
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

BENCH = Path(__file__).resolve().parent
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
    install_tests(target, module, hidden)


def install_tests(target, module, hidden):
    """Replace whatever tests the tree has with the trusted ones."""
    shutil.rmtree(target / "tests", ignore_errors=True)
    shutil.copytree(BENCH / "addons" / module / "tests", target / "tests",
                    ignore=shutil.ignore_patterns("__pycache__"))
    with (target / "tests" / "__init__.py").open("a") as init:
        for path in hidden:
            shutil.copy(path, target / "tests")
            init.write(f"from . import {path.stem}\n")
