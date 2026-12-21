"""Offline regression tests. No installed CLI or model credentials required."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "session.py"
STUB = r'''#!/usr/bin/env python3
import json, os, sys, time, uuid
from pathlib import Path
args = sys.argv[1:]
home = Path(os.environ["GANCAO_SKILLS_HOME"])
with (home / "calls").open("a") as stream:
    print(json.dumps(args), file=stream)
test = os.getenv("CASE")
flag = "resume" if args[0] == "exec" else "--conversation"
sid = args[args.index(flag) + 1] if flag in args and test != "swap" else str(uuid.uuid4())
if args[0] == "exec":
    assert args[-1] == "-" and "禁止再委派" in sys.stdin.read()
    print(json.dumps(dict(type="thread.started", thread_id=sid)), flush=True)
    if test == "hold":
        for _ in range(500):
            if (home / "release").exists(): break
            time.sleep(0.01)
    print(json.dumps(dict(type="item.completed", item=dict(type="agent_message", phase="commentary", text="working"))))
    if test != "partial":
        print(json.dumps(dict(type="item.completed", item=dict(type="agent_message", phase="final_answer", text="ok"))))
    print(json.dumps(dict(type="turn.failed" if test == "error" else "turn.completed")))
else:
    assert args[-2] == "-p" and "禁止再委派" in args[-1]
    assert "DENIED" in args[-1]
    answer = {"empty": " ", "blocked": " **DENIED**：无法读取原件",
              "quote": "规程介绍 auto-denied 和 no output produced"}.get(test, "ok")
    print(json.dumps(dict(conversation_id=sid, status="SUCCESS", response=answer,
                          warning="no output produced" if test=="warning" else "",
                          denied_actions=["read_file"] if test=="deny" else [])))
    if test == "stderr": print("auto-denied", file=sys.stderr)
if test == "exit": sys.exit(2)
'''


@unittest.skipIf(os.name == "nt", "POSIX executable fixtures")
class SessionTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.cwd = self.home / "work"
        self.cwd.mkdir()
        self.state = self.home / "codex-agy-collab" / "state"
        for cli in ("codex", "agy"):
            stub = self.home / cli
            stub.write_text(STUB, encoding="utf-8")
            stub.chmod(0o700)
        self.env = dict(os.environ, GANCAO_SKILLS_HOME=str(self.home),
                        PATH=str(self.home) + os.pathsep + os.environ["PATH"])

    def call(self, *args, case="", cwd=None, ok=True):
        result = subprocess.run([sys.executable, str(SCRIPT), *args], cwd=cwd or self.cwd,
                                env=dict(self.env, CASE=case), text=True, capture_output=True, timeout=10)
        self.assertEqual(result.returncode == 0, ok, result.stderr + result.stdout)
        return result.stdout

    def calls(self):
        return [json.loads(s) for s in (self.home / "calls").read_text().splitlines()]

    def test_interleave(self):
        for target, flag in (("agy", "--conversation"), ("codex", "resume")):
            extra = ["--effort", "medium"] if target == "codex" else []
            a = json.loads(self.call(target, target, "1", "--model", "m", *extra, "-p", "甲").splitlines()[0])
            b = json.loads(self.call(target, target+"-b", "1", "--model", "m", *extra, "-p", "乙").splitlines()[0])
            self.assertNotEqual(a["id"], b["id"])
            self.call(target, target, "2", "-p", "追问")
            args = self.calls()[-1]
            self.assertEqual(args[args.index(flag)+1], a["id"])
            self.assertNotIn("--ephemeral", args)
            if flag == "resume":
                self.assertLess(args.index("-C"), args.index(flag))
                self.assertIn("read-only", args)
            self.assertIn(target, self.call("show").splitlines())
            self.assertEqual(json.loads((self.state / target / "latest.json").read_text())["turn"], 2)

    def test_agy_modes(self):
        for name, mode in (("research", "normal"), ("review", "plan"), ("legacy", "plan")):
            opts = ["--agy-mode", "plan"] if mode == "plan" else []
            self.call("agy", name, "1", "--model", "m", *opts, "-p", "read")
            first = self.state / name / "1.json"
            receipt = json.loads(first.read_text())
            self.assertEqual(receipt.pop("agy_mode"), mode)
            if name == "legacy":
                first.write_text(json.dumps(receipt))
            change = "plan" if mode == "normal" else "normal"
            self.call("agy", name, "2", "--agy-mode", change, "-p", "x", ok=False)
            self.assertFalse((self.state / name / "2.json").exists())
            result = self.call("agy", name, "2", "-p", "next", case="quote")
            self.assertEqual(json.loads(result.splitlines()[0])["agy_mode"], mode)
            for argv in self.calls()[-2:]:
                self.assertNotIn("--dangerously-skip-permissions", argv)
                self.assertEqual("--sandbox" in argv, mode == "plan")
                self.assertEqual("--mode" in argv, mode == "plan")
                if mode == "plan":
                    self.assertEqual(argv[argv.index("--mode")+1], "plan")
        self.call("codex", "mix", "1", "--model", "m", "--effort", "low",
                  "--agy-mode", "normal", "-p", "x", ok=False)
        self.assertEqual(len(self.calls()), 6)

    def test_preflight(self):
        self.call("agy", "a", "1", "--model", "m", "-p", "init")
        follow = ["agy", "a", "2", "-p", "x"]
        self.call(*follow, cwd=self.home, ok=False)
        self.call("agy", "a", "1", "--model", "m", "-p", "again", ok=False)
        self.call("codex", "a", "2", "-p", "x", ok=False)
        self.call("codex", "a", "1", "--model", "m", "--effort", "low", "--write", "x", "-p", "x", ok=False)
        self.call(*follow, "--write", "x", ok=False)
        path = self.state / "a" / "1.json"
        original = json.loads(path.read_text())
        for bad in (dict(turn=2), dict(id="--last"), dict(id=None), dict(branch="other"), dict(head="other"),
                    dict(id="12345678-abcd-4567-abcd-123456789abc")):
            path.write_text(json.dumps(dict(original, **bad)))
            self.call(*follow, ok=False)
        self.assertEqual(len(self.calls()), 1)
        self.call("agy", "b", "1", "--model", "m", "-p", "init")
        path.write_text("")
        self.assertEqual(self.call("show").strip(), "b")

    def test_fail_closed(self):
        for case in ("empty", "deny", "blocked", "stderr", "warning", "swap", "exit", "partial", "error"):
            target = "codex" if case in ("partial", "error") else "agy"
            flags = ["--effort", "low"] if target == "codex" else []
            self.call(target, case, "1", "--model", "m", *flags, "-p", "x")
            self.call(target, case, "2", "-p", "x", case=case, ok=False)
            self.call(target, case, "3", "-p", "x", ok=False)
            root = self.state / case
            self.assertTrue((root / "2.stdout").exists())
            self.assertEqual(json.loads((root / "2.json").read_text())["status"], "unconfirmed")
            self.assertEqual(json.loads((root / "latest.json").read_text())["turn"], 1)

    def test_caller_timeout(self):
        args = ["codex", "busy", "1", "--model", "m", "--effort", "low", "-p", "x"]
        with subprocess.Popen([sys.executable, str(SCRIPT), *args], cwd=self.cwd,
                              env=dict(self.env, CASE="hold"), stdout=subprocess.DEVNULL) as p:
            try:
                with self.assertRaises(subprocess.TimeoutExpired):
                    p.wait(timeout=0.05)
                raw = self.state / "busy" / "1.stdout"
                for _ in range(200):
                    if raw.exists() and raw.stat().st_size: break
                    time.sleep(0.01)
                self.assertIn("thread.started", raw.read_text())
                self.assertIn("pending", self.call("show", "busy"))
                self.call(*args, ok=False)
                self.call("codex", "busy", "2", "-p", "x", ok=False)
                self.assertEqual(len(self.calls()), 1)
            finally:
                (self.home / "release").touch()
            self.assertEqual(p.wait(timeout=5), 0)
        self.call("codex", "busy", "2", "-p", "x")
        self.assertEqual(len(self.calls()), 2)


if __name__ == "__main__":
    unittest.main()
