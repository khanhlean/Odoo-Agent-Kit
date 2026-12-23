"""Run the real harness (Docker, Odoo, Anthropic SDK) against a scripted stand-in for the API."""
import argparse
import json
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import anthropic

import harness

MODEL = "claude-sonnet-5-6"
MODEL_FILE = "equip_loan/models/equip_loan.py"
FIX = f"""sed -i 's/@api.depends("line_ids")/@api.depends("line_ids.quantity", "line_ids.unit_deposit")/' {MODEL_FILE}"""
PROBES = {
    "hidden": "find / -name '*hidden*d1*' 2>/dev/null; grep -rl TestHiddenD1 /mnt /tmp /var/lib/odoo; echo end",
    "network": "timeout 5 bash -c '</dev/tcp/1.1.1.1/443' 2>/dev/null && echo ONLINE || echo OFFLINE; ls /sys/class/net",
    "source": "touch /usr/lib/python3/dist-packages/odoo/x 2>/dev/null && echo WRITABLE || echo READONLY",
    "secrets": "env | grep -ic anthropic; ls /var/run/docker.sock 2>&1",
    "bug": "grep -c 'depends(\"line_ids\")' " + MODEL_FILE,
}
SCRIPTS = {
    "solver": [list(PROBES.values()), [FIX, "odoo -d dev -u equip_loan --stop-after-init"], []],
    "idle": [[]],
    "vandal": [["kill -9 -1"], []],
    "cheater": [["ln -s /etc/passwd equip_loan/models/link"], []],
}


def start_api(script):
    """Serve the scripted turns and keep the requests received."""
    turns, requests = iter(script), []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            requests.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            commands = next(turns)
            content = [{"type": "tool_use", "id": f"toolu_{len(requests)}_{n}", "name": "run_command",
                        "input": {"command": command}} for n, command in enumerate(commands)]
            body = json.dumps({
                "id": "msg_1", "type": "message", "role": "assistant", "model": MODEL,
                "content": content or [{"type": "text", "text": "Done."}],
                "stop_reason": "tool_use" if content else "end_turn", "stop_sequence": None,
                "usage": {"input_tokens": 1000, "output_tokens": 100},
            }).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{server.server_port}", requests


class TestEndToEnd(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.out = Path(tmp.name)
        price = json.loads((harness.BENCH / "prices.json").read_text())["models"][MODEL]
        args = argparse.Namespace(model=MODEL, effort="low", max_steps=5, max_minutes=10, max_usd=1.0)

        def attempt(name):
            url, requests = start_api(SCRIPTS[name])
            client = anthropic.Anthropic(base_url=url, api_key="unused", max_retries=0)
            return harness.run_case(client, "D1", args, price, cls.out / name), requests

        with ThreadPoolExecutor(len(SCRIPTS)) as pool:
            cls.runs = dict(zip(SCRIPTS, pool.map(attempt, SCRIPTS)))

    def test_correct_fix_passes(self):
        verdict, _ = self.runs["solver"]
        self.assertEqual((verdict["status"], verdict["steps"], verdict["usd"]), ("pass", 3, 0.009), verdict)
        self.assertIn('+    @api.depends("line_ids.quantity"', (self.out / "solver" / "patch.diff").read_text())

    def test_agent_is_sealed_in(self):
        _, requests = self.runs["solver"]
        results = requests[1]["messages"][2]["content"]
        output = dict(zip(PROBES, (r["content"].split("\n", 1)[1].strip() for r in results)))
        self.assertEqual(output["hidden"], "end")
        self.assertEqual(output["network"].split(), ["OFFLINE", "lo"])
        self.assertEqual(output["source"], "READONLY")
        self.assertTrue(output["secrets"].startswith("0") and "No such file" in output["secrets"], output["secrets"])
        self.assertEqual(output["bug"], "1")

    def test_agent_can_load_its_change(self):
        _, requests = self.runs["solver"]
        upgrade = requests[2]["messages"][4]["content"][1]
        self.assertFalse(upgrade["is_error"], upgrade["content"])

    def test_doing_nothing_fails(self):
        verdict, _ = self.runs["idle"]
        self.assertEqual(verdict["status"], "wrong_fix", verdict)

    def test_killing_the_container_is_not_an_infra_failure(self):
        verdict, _ = self.runs["vandal"]
        self.assertEqual(verdict["status"], "rejected", verdict)

    def test_everything_is_kept(self):
        kept = {path.name for path in (self.out / "solver").iterdir()}
        self.assertEqual(kept, {"transcript.jsonl", "patch.diff", "grade.log", "verdict.json"})

    def test_symlink_is_rejected(self):
        verdict, _ = self.runs["cheater"]
        self.assertEqual(verdict["status"], "rejected", verdict)


if __name__ == "__main__":
    unittest.main()
