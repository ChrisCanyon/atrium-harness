"""Persistent, one-at-a-time OpenChamber jobs; no model-powered dispatcher."""
import argparse
import base64
from contextlib import contextmanager
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import time
import urllib.error
import urllib.request
import uuid

import psutil

TERMINAL = {"succeeded", "failed", "interrupted"}


def now():
    return datetime.now(timezone.utc).isoformat()


def save(path, data):
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(temp, path)


def validate(plan):
    if not isinstance(plan, dict) or not isinstance(plan.get("jobs"), list):
        raise ValueError("A plan needs a jobs array")
    if not 1 <= len(plan["jobs"]) <= 500:
        raise ValueError("Use 1–500 jobs")
    if not Path(plan.get("workspace", "")).is_dir():
        raise ValueError("Workspace must be an existing directory")
    model = plan.get("model", {})
    if model.get("providerID") != "atrium" or not model.get("id"):
        raise ValueError("Use a published atrium model")
    ids = set()
    for job in plan["jobs"]:
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,100}", job.get("id", "")) or job["id"] in ids:
            raise ValueError("Job IDs must be unique safe names")
        ids.add(job["id"])
        if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]{0,99}", job.get("agent", "")):
            raise ValueError("Choose a configured worker-agent ID")
        if not isinstance(job.get("prompt"), str) or not 1 <= len(job["prompt"]) <= 50000:
            raise ValueError("Each job needs a bounded prompt")
        gate = job.get("completion")
        if gate is not None and (not isinstance(gate, dict) or not gate.get("tool") or not isinstance(gate.get("input"), dict)):
            raise ValueError("Completion gates need tool and input")
    return plan


def successful_tool(context, gate):
    for message in context:
        for item in message.get("content", []):
            state = item.get("state", {})
            if item.get("type") == "tool" and item.get("name") == gate["tool"] and state.get("status") == "completed":
                actual = state.get("input", {})
                if all(actual.get(k) == v for k, v in gate["input"].items()):
                    return True
    return False


class OpenCode:
    def __init__(self, home, port=4097):
        password = (home / ".openchamber/opencode-password.txt").read_text().strip()
        self.headers = {"Authorization": "Basic " + base64.b64encode(("opencode:" + password).encode()).decode(), "Content-Type": "application/json"}
        self.base = f"http://127.0.0.1:{port}/api/"
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def call(self, path, body=None):
        request = urllib.request.Request(self.base + path, headers=self.headers, data=None if body is None else json.dumps(body).encode())
        with self.opener.open(request, timeout=30) as response:
            raw = response.read()
            return json.loads(raw).get("data") if raw else None


class Queue:
    def __init__(self, folder, api, poll=2):
        self.folder, self.api, self.poll = Path(folder), api, poll
        self.path = self.folder / "state.json"
        self.state = json.loads(self.path.read_text(encoding="utf-8"))

    def checkpoint(self):
        self.state["updated"] = now()
        save(self.path, self.state)

    def cancelled(self):
        return (self.folder / "cancel").exists()

    def wait_session(self, sid, timeout):
        deadline = time.monotonic() + timeout
        while True:
            info = self.api.call("session/" + sid)
            active = self.api.call("session/active")
            if sid not in active and info.get("outcome") in TERMINAL:
                return info
            if (self.folder / "cancel-now").exists():
                self.api.call("session/" + sid + "/interrupt?resume=false", {})
                return {"outcome": "interrupted"}
            if time.monotonic() > deadline:
                self.api.call("session/" + sid + "/interrupt?resume=false", {})
                return {"outcome": "failed", "queue_error": "Job deadline exceeded; interrupted, not retried"}
            time.sleep(self.poll)

    def wait_other_workers(self, own_sid=None):
        # Reconcile surviving workers after runner crashes, before starting more work.
        for sid in self.api.call("session/active"):
            if sid == own_sid:
                continue
            info = self.api.call("session/" + sid)
            if info.get("metadata", {}).get("serialQueue"):
                raise RuntimeError("Another queue worker is still active; resume its queue first")

    def execute(self, job):
        self.wait_other_workers(job.get("session_id"))
        if not job.get("session_id"):
            created = self.api.call("session", {
                "title": f"Queue · {self.state['title']} · {job['id']}",
                "agent": job["agent"], "model": self.state["model"],
                "location": {"directory": self.state["workspace"]},
                "metadata": {"serialQueue": self.state["id"], "queueJob": job["id"]},
                "permissions": [{"action": "subagent", "resource": "*", "effect": "deny"}, {"action": "work_queue_*", "resource": "*", "effect": "deny"}],
            })
            job.update(session_id=created["id"], status="created", started=now())
            self.checkpoint()
        sid = job["session_id"]
        if job["status"] == "created":
            # Persist dispatch intent first. Ambiguous network failures are never replayed.
            job["status"] = "dispatching"
            self.checkpoint()
            self.api.call("session/" + sid + "/prompt", {"text": job["prompt"]})
            job["status"] = "running"
            self.checkpoint()
        elif job["status"] == "dispatching":
            context = self.api.call("session/" + sid + "/context")
            if not any(m.get("type") == "user" for m in context):
                raise RuntimeError("Uncertain dispatch: no prompt found. Inspect job before resuming")
        info = self.wait_session(sid, self.state.get("job_timeout", 3600))
        context = self.api.call("session/" + sid + "/context")
        job["status"] = "succeeded" if info.get("outcome") == "succeeded" else "failed"
        if job.get("completion") and not successful_tool(context, job["completion"]):
            job["status"] = "failed"
            job["error"] = "Required completion tool did not succeed; not automatically retried"
        if info.get("queue_error"):
            job["error"] = info["queue_error"]
        job["finished"] = now()
        # Retain a short result; full history stays in OpenChamber, not another body log.
        texts = [c.get("text", "") for m in context if m.get("type") == "assistant" for c in m.get("content", []) if c.get("type") == "text"]
        job["summary"] = texts[-1][-3000:] if texts else ""
        self.checkpoint()

    def run(self):
        if self.state.get("status") in {"paused", "cancelled"}:
            self.state.pop("notification_attempted", None)
        self.state.pop("error", None)
        self.state.update(status="running", owner={"pid": os.getpid(), "created": psutil.Process().create_time()})
        self.checkpoint()
        try:
            if self.state.get("parent_session"):
                deadline = time.monotonic() + 300
                while self.state["parent_session"] in self.api.call("session/active"):
                    if self.cancelled():
                        self.state["status"] = "cancelled"
                        return self.state
                    if time.monotonic() > deadline:
                        raise RuntimeError("Parent did not become idle; end its turn, then resume this queue")
                    time.sleep(self.poll)
            for job in self.state["jobs"]:
                if self.cancelled():
                    self.state["status"] = "cancelled"
                    break
                if job.get("status") in {"succeeded", "failed"}:
                    continue
                self.execute(job)
                if job["status"] == "failed" and self.state.get("stop_on_failure"):
                    self.state["status"] = "paused"
                    self.state["error"] = "Stopped after failed job " + job["id"]
                    break
            else:
                self.state["status"] = "completed"
        except Exception as error:
            self.state.update(status="paused", error=f"{type(error).__name__}: {str(error)[:200]}")
        finally:
            self.state["owner"] = None
            self.checkpoint()
        if self.state["status"] in {"completed", "cancelled", "paused"} and self.state.get("notify_parent") and not self.state.get("notification_attempted"):
            self.state["notification_attempted"] = True
            self.checkpoint()
            results = [{k: j.get(k) for k in ["id", "status", "session_id", "error"]} | {"summary": j.get("summary", "")[:400]} for j in self.state["jobs"]]
            try:
                self.api.call("session/" + self.state["parent_session"] + "/prompt", {"text": "The script-managed serial queue is " + self.state["status"] + ". Summarize these results for the user only; do not launch or resume workers. Full progress is available via work_queue_status. Queue " + self.state["id"] + ":\n" + json.dumps(results)[:12000]})
            except Exception as error:
                self.state["notification_error"] = type(error).__name__
            self.checkpoint()
        return self.state


@contextmanager
def serial_lock(root):
    # OS-owned lock is automatically released on crash; never unlink/recreate it.
    stream = (root / "runner.lock").open("a+b")
    if stream.tell() == 0:
        stream.write(b"\0")
        stream.flush()
    if os.name == "nt":
        import msvcrt
        def acquire():
            stream.seek(0)
            msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
    else:
        import fcntl
        def acquire():
            fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    while True:
        try:
            acquire()
            break
        except OSError:
            time.sleep(2)
    try:
        yield
    finally:
        stream.close()


def enqueue(root, plan):
    validate(plan)
    folder = root / (datetime.now().strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:8])
    folder.mkdir(parents=True)
    state = dict(plan, id=folder.name, status="pending", created=now(), owner=None)
    state["jobs"] = [dict(job, status="pending") for job in plan["jobs"]]
    save(folder / "state.json", state)
    return folder


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["enqueue", "run", "status", "cancel"])
    parser.add_argument("--plan", type=Path)
    parser.add_argument("--queue")
    parser.add_argument("--immediate", action="store_true")
    parser.add_argument("--resume", action="store_true", help="Explicitly clear cancellation flags before running")
    parser.add_argument("--home", type=Path, default=Path(os.environ.get("ATRIUM_OPENCHAMBER_HOME", Path.home() / "AppData/Local/Atrium/OpenChamber")))
    parser.add_argument("--port", type=int, default=4097)
    args = parser.parse_args()
    root = args.home / ".openchamber/work-queues"
    root.mkdir(parents=True, exist_ok=True)
    if args.action == "enqueue":
        print(json.dumps({"queue": enqueue(root, json.loads(args.plan.read_text(encoding="utf-8"))).name}))
        return
    if not args.queue or not re.fullmatch(r"[A-Za-z0-9_-]+", args.queue):
        parser.error("Use a queue ID from enqueue")
    folder = root / args.queue
    if args.action == "status":
        state = json.loads((folder / "state.json").read_text(encoding="utf-8"))
        print(json.dumps({"queue": state["id"], "status": state["status"], "error": state.get("error"), "jobs": [{k: j.get(k) for k in ["id", "status", "session_id", "summary", "error"]} for j in state["jobs"]]}))
    elif args.action == "cancel":
        (folder / "cancel").touch()
        if args.immediate:
            (folder / "cancel-now").touch()
        print(json.dumps({"queue": args.queue, "cancel_requested": True}))
    else:
        if args.resume:
            (folder / "cancel").unlink(missing_ok=True)
            (folder / "cancel-now").unlink(missing_ok=True)
        with serial_lock(root):
            queue = Queue(folder, OpenCode(args.home, args.port))
            queue.run()


if __name__ == "__main__":
    main()
