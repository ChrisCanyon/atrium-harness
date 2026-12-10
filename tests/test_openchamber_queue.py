import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
import subprocess
import sys

SPEC = importlib.util.spec_from_file_location("harness_queue", Path(__file__).resolve().parents[1] / "scripts/openchamber-queue.py")
Q = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(Q)


class FakeCode:
    def __init__(self):
        self.sessions = {}
        self.prompts = []
        self.fail_after_dispatch = False

    def call(self, path, body=None):
        if path.startswith("location?"):
            return {}
        if path.startswith("agent/"):
            return {"mode": "subagent"}
        if path == "session/active":
            return {}
        if path == "session":
            sid = "s" + str(len(self.sessions))
            self.sessions[sid] = dict(body, outcome="succeeded")
            return {"id": sid}
        sid = path.split("/")[1]
        if path.endswith("/prompt"):
            self.prompts.append(sid)
            if self.fail_after_dispatch:
                self.fail_after_dispatch = False
                raise OSError("connection lost after server accepted prompt")
            return None
        if path.endswith("/context"):
            return [{"type": "user", "text": "accepted"}, {"type": "assistant", "content": [
                {"type": "tool", "name": "gmail_unlabel_message", "state": {"status": "completed", "input": {"messageId": "abc", "labelIds": ["UNREAD"]}}},
                {"type": "text", "text": "done"},
            ]}]
        return self.sessions.get(sid, {"outcome": "succeeded"})


class QueueTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.plan = {"title": "test", "workspace": str(self.root), "model": {"providerID": "atrium", "id": "dragon"}, "jobs": [
            {"id": str(i), "agent": "tools-worker", "prompt": "one task"} for i in range(3)
        ]}

    def test_serial_jobs_and_only_one_final_parent_prompt(self):
        self.plan.update(parent_session="parent", notify_parent=True)
        folder = Q.enqueue(self.root, self.plan)
        api = FakeCode()
        state = Q.Queue(folder, api, poll=0).run()
        self.assertEqual(state["status"], "completed")
        self.assertEqual(api.prompts, ["s0", "s1", "s2", "parent"])
        self.assertTrue(all("parentID" not in s for s in api.sessions.values()))
        Q.Queue(folder, api, poll=0).run()
        self.assertEqual(api.prompts, ["s0", "s1", "s2", "parent"])

    def test_ambiguous_dispatch_resumes_same_session_without_replaying(self):
        folder = Q.enqueue(self.root, self.plan)
        api = FakeCode()
        api.fail_after_dispatch = True
        self.assertEqual(Q.Queue(folder, api, poll=0).run()["status"], "paused")
        self.assertEqual(Q.Queue(folder, api, poll=0).run()["status"], "completed")
        self.assertEqual(api.prompts, ["s0", "s1", "s2"])

    def test_failed_completion_not_automatically_retried(self):
        self.plan["jobs"][0]["completion"] = {"tool": "gmail_unlabel_message", "input": {"messageId": "different"}}
        folder = Q.enqueue(self.root, self.plan)
        api = FakeCode()
        state = Q.Queue(folder, api, poll=0).run()
        self.assertEqual(state["jobs"][0]["status"], "failed")
        Q.Queue(folder, api, poll=0).run()
        self.assertEqual(api.prompts.count("s0"), 1)

    def test_cancel_between_jobs(self):
        folder = Q.enqueue(self.root, self.plan)
        (folder / "cancel").touch()
        api = FakeCode()
        self.assertEqual(Q.Queue(folder, api, poll=0).run()["status"], "cancelled")
        self.assertFalse(api.prompts)

    def test_fail_fast_does_not_dispatch_remaining_jobs(self):
        self.plan["stop_on_failure"] = True
        self.plan["jobs"][0]["completion"] = {"tool": "missing", "input": {}}
        folder = Q.enqueue(self.root, self.plan)
        api = FakeCode()
        self.assertEqual(Q.Queue(folder, api, poll=0).run()["status"], "paused")
        self.assertEqual(api.prompts, ["s0"])

    def test_orphan_worker_blocks_new_work(self):
        folder = Q.enqueue(self.root, self.plan)
        api = FakeCode()
        base = api.call
        api.call = lambda path, body=None: {"orphan": {"type": "running"}} if path == "session/active" else ({"metadata": {"serialQueue": "other"}} if path == "session/orphan" else base(path, body))
        self.assertEqual(Q.Queue(folder, api, poll=0).run()["status"], "paused")
        self.assertFalse(api.prompts)

    def test_invalid_plans(self):
        self.plan["jobs"][0]["agent"] = "../invalid"
        with self.assertRaises(ValueError):
            Q.validate(self.plan)

    def test_os_lock_serializes_two_runner_processes(self):
        code = """import importlib.util,sys,time,json
from pathlib import Path
s=importlib.util.spec_from_file_location('q',sys.argv[1]);q=importlib.util.module_from_spec(s);s.loader.exec_module(q)
root=Path(sys.argv[2])
with q.serial_lock(root):
 start=time.time();time.sleep(.25);end=time.time()
 (root/sys.argv[3]).write_text(json.dumps([start,end]))
"""
        args = [sys.executable, "-c", code, str(Path(Q.__file__)), str(self.root)]
        kwargs = {"creationflags": subprocess.CREATE_NO_WINDOW} if sys.platform == "win32" else {}
        first = subprocess.Popen(args + ["a.json"], **kwargs)
        second = subprocess.Popen(args + ["b.json"], **kwargs)
        try:
            self.assertEqual(first.wait(timeout=10), 0)
            self.assertEqual(second.wait(timeout=10), 0)
            spans = sorted(json.loads((self.root / n).read_text()) for n in ["a.json", "b.json"])
            self.assertGreaterEqual(spans[1][0], spans[0][1])
        finally:
            for process in [first, second]:
                if process.poll() is None:
                    process.terminate()
                    process.wait(timeout=5)


if __name__ == "__main__":
    unittest.main()
