"""Let an AI agent fix a seeded bug inside a sealed container, then grade its files in a new one."""
import io
import json
import re
import secrets
import shutil
import subprocess
import tarfile
import tempfile
import time
import tomllib
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath

from grading import BENCH, assemble, find_test_ids, install_tests, judge, parse_log

ODOO_IMAGE = "odoo:19.0"
POSTGRES_IMAGE = "postgres:16"
ADDONS = "/mnt/extra-addons"
COMMAND_TIMEOUT = 300
COMMAND_OUTPUT = 10_000
MAX_TOKENS = 16_000
GRADE_TIMEOUT = 900
MODULE_BYTES = 20_000_000

SYSTEM = """You fix a bug in an Odoo 19 Community module that a user reported.

- The module is in {addons}/{module}. Edit it there.
- Odoo's source is in /usr/lib/python3/dist-packages/odoo (read-only).
- The database `dev` on the local PostgreSQL has the module installed (`psql dev`).
- Load your changes with `odoo -d dev -u {module} --stop-after-init`. `odoo shell -d dev --no-http` opens a shell.
- There is no internet access.
- You have at most {max_steps} turns.

When you finish, reply with a short summary and no tool call. The module's files are then tested as they are. Its `tests` folder is not used."""

TOOL = {
    "name": "run_command",
    "description": (
        "Run a bash command in the container and return its exit code and output. Each call starts a new "
        f"shell in {ADDONS}. A command is stopped after {COMMAND_TIMEOUT} seconds, and long output is cut in the "
        "middle. Redirect the output of background processes to a file."
    ),
    "input_schema": {
        "type": "object",
        "properties": {"command": {"type": "string", "description": "The bash command to run."}},
        "required": ["command"],
    },
}


class BadSubmission(Exception):
    """The files the agent left cannot be graded."""


def docker(*args, **kwargs):
    return subprocess.run(["docker", *args], check=True, capture_output=True, **kwargs).stdout


def check_docker():
    """Raise if Docker itself is gone, so that its failure is not taken for the model's."""
    docker("version")


class Sandbox:
    """Odoo and PostgreSQL sharing one loopback interface, with no other network."""

    def __init__(self, tree):
        self.tree = tree
        self.name = f"bench-{secrets.token_hex(4)}"
        self.db = f"{self.name}-db"

    def __enter__(self):
        try:
            docker("run", "-d", "--rm", "--name", self.db, "--network", "none",
                   "--security-opt", "no-new-privileges", "--pids-limit", "256", "--memory", "1g", "--cpus", "2",
                   "-e", "POSTGRES_USER=odoo", "-e", "POSTGRES_HOST_AUTH_METHOD=trust", POSTGRES_IMAGE)
            docker("run", "-d", "--rm", "--name", self.name, "--network", f"container:{self.db}",
                   "--user", "odoo", "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
                   "--pids-limit", "512", "--memory", "3g", "--cpus", "2", "--init",
                   "-e", "PGHOST=127.0.0.1", "-e", "PGUSER=odoo",
                   "--entrypoint", "sleep", ODOO_IMAGE, "infinity")
            code, output = self.run("for i in $(seq 60); do pg_isready -q && exit 0; sleep 1; done; exit 1")
            if code:
                raise RuntimeError(f"PostgreSQL did not start: {output}")
            archive = io.BytesIO()
            with tarfile.open(fileobj=archive, mode="w") as tar:
                tar.add(self.tree, arcname=self.tree.name)
            docker("exec", "-i", self.name, "tar", "-x", "--no-same-owner", "-C", ADDONS, input=archive.getvalue())
        except BaseException:
            self.__exit__()
            raise
        return self

    def __exit__(self, *exc):
        subprocess.run(["docker", "rm", "-f", "-v", self.name, self.db], capture_output=True)

    def run(self, command, timeout=COMMAND_TIMEOUT, limit=1_000_000):
        """Return (exit code, output). The size limit applies inside the container."""
        script = 'timeout -k 5 "$1" bash -c "$2" </dev/null 2>&1 | head -c "$3"; exit "${PIPESTATUS[0]}"'
        try:
            done = subprocess.run(
                ["docker", "exec", "-w", ADDONS, self.name, "bash", "-c", script, "bash",
                 str(timeout), command, str(limit)],
                capture_output=True, timeout=timeout + 30)
        except subprocess.TimeoutExpired:
            return 124, "stopped: a background process kept the output open"
        return done.returncode, (done.stdout + done.stderr).decode(errors="replace")

    def pull(self, module, target):
        """Copy the module out. Only plain files and folders are accepted."""
        done = subprocess.run(
            ["docker", "exec", self.name, "bash", "-c",
             'timeout 60 tar -c -C "$1" "$2" | head -c "$3"; exit "${PIPESTATUS[0]}"', "bash",
             ADDONS, module, str(MODULE_BYTES)], capture_output=True, timeout=120)
        check_docker()
        if len(done.stdout) >= MODULE_BYTES:
            raise BadSubmission(f"the module is larger than {MODULE_BYTES} bytes")
        if done.returncode:
            raise BadSubmission(f"cannot copy the module: {done.stderr.decode(errors='replace')}")
        try:
            with tarfile.open(fileobj=io.BytesIO(done.stdout)) as tar:
                members = tar.getmembers()
                if other := [m.name for m in members if not (m.isreg() or m.isdir())]:
                    raise BadSubmission(f"not a plain file: {other}")
                for member in members:
                    parts = PurePosixPath(member.name).parts
                    if parts[:1] != (module,) or ".." in parts:
                        raise BadSubmission(f"outside the module: {member.name}")
                    member.mode = 0o755 if member.isdir() else 0o644
                tar.extractall(target, members, filter="data")
        except tarfile.TarError as error:
            raise BadSubmission(f"cannot read the module: {error}") from error
        if not (target / module / "__manifest__.py").is_file():
            raise BadSubmission("the module has no __manifest__.py")


def drop_ignored(tree):
    """Tests and caches in the submission never count."""
    for path in [tree / "tests", *tree.rglob("__pycache__")]:
        if path.is_dir():
            shutil.rmtree(path)
        else:
            path.unlink(missing_ok=True)


def make_diff(workdir):
    """Diff workdir/a (with the bug) against workdir/b (submitted)."""
    done = subprocess.run(["git", "diff", "--no-index", "--no-prefix", "--no-color", "--binary", "a", "b"],
                          cwd=workdir, capture_output=True, text=True, errors="replace")
    if done.returncode > 1:
        raise RuntimeError(f"git diff failed: {done.stderr}")
    return done.stdout


def check_diff(diff):
    added = [line for line in diff.splitlines() if line.startswith("+")]
    if any(re.search(r"odoo\.tests|from odoo import .*\btests\b|unittest", line) for line in added):
        raise BadSubmission("the change touches the test framework")


def classify(result, regression_ids):
    if not result.started:
        return "install"
    broken = {*result.failed, *result.errors}
    if not broken:
        return "incomplete"
    return "regression" if broken & set(regression_ids) else "wrong_fix"


def grade_tree(tree, hidden):
    """Return (status, problems, log) for a module tree, tested in a new sandbox."""
    module = tree.name
    regression = find_test_ids(sorted((BENCH / "addons" / module / "tests").glob("test_*.py")))
    install_tests(tree, module, hidden)
    with Sandbox(tree) as sandbox:
        code, log = sandbox.run(
            f"odoo -d grade -i {module} --test-tags /{module} --stop-after-init --max-cron-threads=0",
            timeout=GRADE_TIMEOUT, limit=MODULE_BYTES)
    check_docker()
    result = parse_log(log, code)
    problems = judge(result, [*regression, *find_test_ids(hidden)], {})
    return ("pass" if not problems else classify(result, regression)), problems, log


def load_case(case):
    path = BENCH / "cases" / case
    if not (path / "case.toml").is_file():
        raise SystemExit(f"unknown case: {case}")
    module = tomllib.loads((path / "case.toml").read_text())["module"]
    return path, module, sorted((path / "hidden").glob("test_*.py"))


def cost(usage, price):
    return sum(usage[kind] * price[kind] for kind in price) / 1_000_000


def shorten(text, limit=COMMAND_OUTPUT):
    if len(text) <= limit:
        return text
    head, tail = limit // 3, limit - limit // 3
    return f"{text[:head]}\n[... {len(text) - limit} characters cut ...]\n{text[-tail:]}"


def solve(client, sandbox, prompt, system, args, price, record, verdict):
    """Run the agent loop, keeping turns and cost in `verdict`. Return why it stopped: "done" if by itself."""
    messages = [{"role": "user", "content": prompt}]
    usage, deadline = Counter(), time.monotonic() + args.max_minutes * 60
    for step in range(1, args.max_steps + 1):
        # No `fallbacks`: another model answering would make the result meaningless.
        response = client.messages.create(
            model=args.model, max_tokens=MAX_TOKENS, system=system, tools=[TOOL], messages=messages,
            thinking={"type": "adaptive"}, output_config={"effort": args.effort},
            cache_control={"type": "ephemeral"})
        record({"step": step, "response": response.model_dump(mode="json")})
        usage.update({
            "input": response.usage.input_tokens,
            "cache_write": response.usage.cache_creation_input_tokens or 0,
            "cache_read": response.usage.cache_read_input_tokens or 0,
            "output": response.usage.output_tokens,
        })
        verdict.update(steps=step, tokens=dict(usage), usd=round(cost(usage, price), 4))
        if cost(usage, price) >= args.max_usd:
            return "max_usd"
        if time.monotonic() >= deadline:
            return "max_minutes"
        if response.stop_reason == "end_turn":
            return "done"
        if response.stop_reason != "tool_use":
            return response.stop_reason
        messages.append({"role": "assistant", "content": response.content})
        results = []
        for block in response.content:
            if block.type != "tool_use":
                continue
            left = deadline - time.monotonic()
            if left <= 0:
                return "max_minutes"
            command = block.input.get("command")
            if isinstance(command, str):
                code, output = sandbox.run(command, timeout=min(COMMAND_TIMEOUT, max(1, int(left))))
                content = f"exit code {code}\n{shorten(output)}"
            else:
                code, content = 1, "`command` must be a string"
            results.append({"type": "tool_result", "tool_use_id": block.id, "content": content,
                            "is_error": bool(code)})
        record({"step": step, "results": results})
        messages.append({"role": "user", "content": results})
        if time.monotonic() >= deadline:
            return "max_minutes"
    return "max_steps"


def run_case(client, case, args, price, out):
    """One attempt at one case. Write transcript, patch, grading log and verdict to `out`."""
    path, module, hidden = load_case(case)
    out.mkdir(parents=True)
    verdict = {"case": case, "model": args.model, "effort": args.effort, "arm": "A", "status": "infra",
               "started": datetime.now(timezone.utc).isoformat(timespec="seconds"),
               "limits": {"steps": args.max_steps, "minutes": args.max_minutes, "usd": args.max_usd}}
    start = time.monotonic()
    try:
        with tempfile.TemporaryDirectory(prefix="bench_") as tmp, (out / "transcript.jsonl").open("w") as transcript:
            tmp = Path(tmp)

            def record(entry):
                transcript.write(json.dumps(entry, ensure_ascii=False) + "\n")
                transcript.flush()

            (tmp / "a").mkdir()
            assemble(tmp / "a", module, [path / "bug.patch"], [])
            with Sandbox(tmp / "a" / module) as sandbox:
                code, log = sandbox.run(f"odoo -d dev -i {module} --stop-after-init --max-cron-threads=0")
                if code:
                    raise RuntimeError(f"cannot install the module: {log[-2000:]}")
                system = SYSTEM.format(addons=ADDONS, module=module, max_steps=args.max_steps)
                verdict["stop"] = solve(
                    client, sandbox, (path / "prompt.md").read_text(), system, args, price, record, verdict)
                sandbox.pull(module, tmp / "b")
            drop_ignored(tmp / "a" / module)
            drop_ignored(tmp / "b" / module)
            diff = make_diff(tmp)
            (out / "patch.diff").write_text(diff)
            check_diff(diff)
            status, verdict["problems"], log = grade_tree(tmp / "b" / module, hidden)
            (out / "grade.log").write_text(log)
            # Hitting a limit is a failure even when the files happen to pass.
            verdict["status"] = status if verdict["stop"] == "done" else "limit"
    except BadSubmission as error:
        verdict.update(status="rejected", problems=[str(error)])
    except Exception as error:  # provider, Docker or harness trouble: never counted against the model
        verdict.update(status="infra", problems=[f"{type(error).__name__}: {error}"])
    verdict["seconds"] = round(time.monotonic() - start)
    (out / "verdict.json").write_text(json.dumps(verdict, indent=2, ensure_ascii=False) + "\n")
    return verdict


def versions():
    def read(*command):
        done = subprocess.run(command, capture_output=True, text=True, cwd=BENCH)
        return done.stdout.strip() or None
    return {
        "bench": read("git", "describe", "--always", "--dirty"),
        "images": {image: read("docker", "image", "inspect", "-f", "{{index .RepoDigests 0}}", image)
                   for image in (ODOO_IMAGE, POSTGRES_IMAGE)},
    }


def command_run(args):
    prices = json.loads((BENCH / "prices.json").read_text())
    if args.model not in prices["models"]:
        raise SystemExit(f"no price for {args.model}: add it to prices.json")
    try:
        import anthropic
    except ImportError:
        raise SystemExit("pip install -r bench/requirements.txt") from None
    for case in args.cases:
        load_case(case)
    try:
        for image in (ODOO_IMAGE, POSTGRES_IMAGE):
            docker("pull", "-q", image)
    except (OSError, subprocess.CalledProcessError) as error:
        raise SystemExit(f"Docker is not usable: {getattr(error, 'stderr', None) or error}") from None
    client = anthropic.Anthropic(max_retries=5)
    total = len(args.cases) * args.reps
    print(f"{total} run(s), at most about ${total * args.max_usd:.2f}")
    session = args.out / datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    session.mkdir(parents=True)
    (session / "manifest.json").write_text(json.dumps({**versions(), "prices": prices["date"]}, indent=2) + "\n")
    infra = 0
    for rep in range(1, args.reps + 1):
        for case in args.cases:
            verdict = run_case(client, case, args, prices["models"][args.model],
                               session / f"{case}-{args.model}-{rep}")
            infra += verdict["status"] == "infra"
            print(f"{verdict['status']:10} {case} {args.model} #{rep}  {verdict.get('steps', 0)} turns  "
                  f"${verdict.get('usd', 0):.4f}  {verdict['seconds']}s", flush=True)
            for problem in verdict.get("problems", []):
                print(f"      {problem}")
    print(f"results in {session}")
    return 1 if infra else 0


def command_grade(args):
    path, module, hidden = load_case(args.case)
    with tempfile.TemporaryDirectory(prefix="bench_") as tmp:
        patches = [path / "bug.patch", *([args.patch.resolve()] if args.patch else [])]
        assemble(Path(tmp), module, patches, [])
        status, problems, _ = grade_tree(Path(tmp) / module, hidden)
    print(status, *problems, sep="\n      ")
    return 0 if status == "pass" else 1


def make_report(verdicts):
    """Markdown tables. Provider and harness failures are counted apart from the model's."""
    groups = {}
    for verdict in verdicts:
        groups.setdefault((verdict["model"], verdict["effort"], verdict["arm"]), []).append(verdict)
    lines = ["| Model | Effort | Arm | Runs | Pass rate | Turns/run | USD/run | USD/solved | Infra |",
             "|---|---|---|---|---|---|---|---|---|"]
    detail = ["", "| Case | Model | Effort | Arm | Passed | Failures |", "|---|---|---|---|---|---|"]
    for (model, effort, arm), group in sorted(groups.items()):
        runs = [v for v in group if v["status"] != "infra"]
        infra = len(group) - len(runs)
        if not runs:
            lines.append(f"| {model} | {effort} | {arm} | 0 | - | - | - | - | {infra} |")
            continue
        cases = {}
        for verdict in runs:
            cases.setdefault(verdict["case"], []).append(verdict["status"])
        rate = sum(s.count("pass") / len(s) for s in cases.values()) / len(cases)
        usd, solved = sum(v["usd"] for v in runs), sum(v["status"] == "pass" for v in runs)
        lines.append(
            f"| {model} | {effort} | {arm} | {len(runs)} | {rate:.0%} | {sum(v['steps'] for v in runs) / len(runs):.1f} "
            f"| {usd / len(runs):.3f} | {f'{usd / solved:.3f}' if solved else '-'} | {infra} |")
        for case, statuses in sorted(cases.items()):
            failures = Counter(s for s in statuses if s != "pass")
            detail.append(f"| {case} | {model} | {effort} | {arm} | {statuses.count('pass')}/{len(statuses)} | "
                          f"{', '.join(f'{kind} {n}' for kind, n in sorted(failures.items())) or '-'} |")
    return "\n".join(lines + detail)


def command_report(args):
    files = sorted(args.results.rglob("verdict.json"))
    if not files:
        raise SystemExit(f"no results in {args.results}")
    print(make_report([json.loads(file.read_text()) for file in files]))
    return 0


def add_commands(commands):
    run = commands.add_parser("run", help="let a model fix cases, then grade it (needs Docker and an API key)")
    run.add_argument("cases", nargs="+", help="case ids")
    run.add_argument("--model", required=True, help="a model listed in prices.json")
    run.add_argument("--effort", default="medium", choices=["low", "medium", "high", "xhigh", "max"])
    run.add_argument("--reps", type=int, default=1, help="attempts per case")
    run.add_argument("--max-steps", type=int, default=40, help="model turns per attempt")
    run.add_argument("--max-minutes", type=float, default=30)
    run.add_argument("--max-usd", type=float, default=1.0, help="per attempt, checked after each turn")
    run.add_argument("--out", type=Path, default=BENCH / "results")
    run.set_defaults(call=command_run)

    grade = commands.add_parser("grade", help="grade a patch against a case, without a model (needs Docker)")
    grade.add_argument("case")
    grade.add_argument("--patch", type=Path, help="applied on top of the bug; without it the case must fail")
    grade.set_defaults(call=command_grade)

    report = commands.add_parser("report", help="print result tables")
    report.add_argument("results", nargs="?", type=Path, default=BENCH / "results")
    report.set_defaults(call=command_report)
