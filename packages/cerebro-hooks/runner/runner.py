#!/usr/bin/env python3
"""cerebro-hooks runner: runs the command of a hook in its own container.

Standard library only. It knows nothing about cerebro: it holds no database credentials and no API
token, takes jobs over HTTP from whoever has the shared secret (`HOOKS_RUNNER_SECRET`), and runs
each one with bash in a directory of its own, with a clean environment and a time limit. A caller that
hangs up ends its job.

    GET  /health   {"status": "ok"}; 401 if a secret is sent and it is not ours
    POST /run      {"hook_id", "hook_name", "timeout", "max_output", "command" | "script" + "args"}
                   -> {"exit_code", "timed_out", "output", "duration_ms"}

Jobs run as the same user as this process, so two things keep them away from the secret: the
process marks itself non-dumpable (a job cannot read its /proc files or attach to it), and children
get an environment built from scratch.
"""

from __future__ import annotations

import ctypes
import hmac
import json
import os
import select
import selectors
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

MIN_SECRET_LENGTH = 32
MAX_REQUEST_BYTES = 1_000_000
MAX_TIMEOUT_SECONDS = 3600
MAX_OUTPUT_CHARS = 100_000
JOB_PATH = "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"
PR_SET_DUMPABLE = 4
TRUNCATED = "[... truncated]\n"


def is_strong_secret(secret: str) -> bool:
    """The same rule as the API's (cerebro_hooks.config)."""
    return len(secret) >= MIN_SECRET_LENGTH and not secret.startswith("change-me") and len(set(secret)) >= 8


def kill_group(pid: int) -> None:
    try:
        os.killpg(pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        pass


def execute(argv: list[str], cwd: str, env: dict[str, str], timeout: float, max_output: int, abandoned) -> dict:
    """Runs `argv` in a process group of its own. The group is killed at the time limit, when whoever
    asked is gone (`abandoned()`), and again when the command is over, so nothing it left behind in it
    goes on. Keeps the end of the output."""
    started = time.monotonic()
    deadline = started + timeout
    keep = max_output * 4  # bytes: enough for max_output characters
    output = bytearray()
    cut = timed_out = eof = False
    process = subprocess.Popen(
        argv,
        cwd=cwd,
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        start_new_session=True,
    )
    pipe = process.stdout.fileno()
    os.set_blocking(pipe, False)
    drain_until = None  # set once the command ended: something it started may hold the pipe open
    try:
        with selectors.DefaultSelector() as selector:
            selector.register(pipe, selectors.EVENT_READ)
            while True:
                now = time.monotonic()
                if process.poll() is not None:
                    drain_until = drain_until or now + 0.5
                    if eof or now >= drain_until:
                        break
                elif now >= deadline or abandoned():
                    timed_out = now >= deadline
                    kill_group(process.pid)
                    process.wait()
                    continue
                if eof:  # it closed its output and goes on
                    time.sleep(0.05)
                    continue
                if not selector.select(0.05):
                    continue
                try:
                    chunk = os.read(pipe, 65536)
                except BlockingIOError:
                    continue
                if not chunk:
                    eof = True
                    selector.unregister(pipe)
                    continue
                output += chunk
                if len(output) > keep:
                    del output[:-keep]
                    cut = True
    finally:
        kill_group(process.pid)
        process.stdout.close()
        process.wait()
    text = output.decode("utf-8", errors="replace")
    if len(text) > max_output:
        text, cut = text[-max_output:], True
    return {
        "exit_code": process.returncode,
        "timed_out": timed_out,
        "output": (TRUNCATED if cut else "") + text,
        "duration_ms": int((time.monotonic() - started) * 1000),
    }


class Runner:
    def __init__(self, secret: str, work_dir: str, max_jobs: int = 10, *, sweep: bool = False):
        self.secret = secret
        self.work_dir = work_dir
        self.max_jobs = max_jobs
        # Only inside our own container (main): kill every other process when nothing is running.
        self.sweep = sweep
        self.running: set[str] = set()
        self.lock = threading.Lock()

    def authorized(self, header: str | None) -> bool:
        return hmac.compare_digest((header or "").encode("utf-8", "replace"), f"Bearer {self.secret}".encode())

    def run(self, job: dict, abandoned=lambda: False) -> tuple[int, dict]:
        hook_id = job.get("hook_id")
        command, script, args = job.get("command"), job.get("script"), job.get("args", [])
        timeout, max_output = job.get("timeout"), job.get("max_output", 16_000)
        if (
            not isinstance(hook_id, str)
            or (isinstance(command, str)) == (isinstance(script, str))
            or not (isinstance(args, list) and all(isinstance(a, str) for a in args))
            or not isinstance(timeout, int)
            or not isinstance(max_output, int)
        ):
            return 422, {"error": "not a job"}
        with self.lock:
            if hook_id in self.running:
                return 409, {"error": "this hook is already running"}
            if len(self.running) >= self.max_jobs:
                return 429, {"error": "too many jobs"}
            self.running.add(hook_id)
        directory = None
        try:
            directory = tempfile.mkdtemp(prefix="job-", dir=self.work_dir)
            env = {
                "PATH": JOB_PATH,
                "HOME": directory,
                "TMPDIR": directory,
                "LANG": "C.UTF-8",
                "CEREBRO_HOOK_ID": hook_id,
                "CEREBRO_HOOK_NAME": str(job.get("hook_name", "")),
            }
            if script is None:
                argv = ["bash", "-c", command]
            else:
                path = os.path.join(directory, "script.sh")
                with open(path, "w", encoding="utf-8", newline="") as file:
                    file.write(script)
                argv = ["bash", path, *args]
            return 200, execute(
                argv,
                directory,
                env,
                min(max(timeout, 1), MAX_TIMEOUT_SECONDS),
                min(max(max_output, 100), MAX_OUTPUT_CHARS),
                abandoned,
            )
        except (OSError, ValueError) as exc:  # no space, a NUL in an argument, too long an argument list
            return 200, {"exit_code": 126, "timed_out": False, "output": f"could not run: {exc}", "duration_ms": 0}
        finally:
            if directory is not None:
                shutil.rmtree(directory, ignore_errors=True)
            with self.lock:
                self.running.discard(hook_id)
                if self.sweep and not self.running:
                    # What left its process group (setsid) goes now. Spares PID 1 and ourselves.
                    try:
                        os.kill(-1, signal.SIGKILL)
                    except ProcessLookupError:
                        pass


def make_server(runner: Runner, host: str, port: int) -> ThreadingHTTPServer:
    class Handler(BaseHTTPRequestHandler):
        timeout = 30  # for reading a request

        def answer(self, code: int, body: dict) -> None:
            data = json.dumps(body).encode()
            self.send_response(code)
            self.send_header("content-type", "application/json")
            self.send_header("content-length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self) -> None:
            header = self.headers.get("authorization")
            if self.path != "/health":
                self.answer(404, {"error": "not found"})
            elif header is not None and not runner.authorized(header):
                self.answer(401, {"error": "wrong secret"})
            else:
                self.answer(200, {"status": "ok"})

        def do_POST(self) -> None:
            if not runner.authorized(self.headers.get("authorization")):
                self.answer(401, {"error": "wrong secret"})
                return
            if self.path != "/run":
                self.answer(404, {"error": "not found"})
                return
            try:
                length = int(self.headers.get("content-length", ""))
                if not 0 < length <= MAX_REQUEST_BYTES:
                    raise ValueError("size")
                job = json.loads(self.rfile.read(length))
                if not isinstance(job, dict):
                    raise ValueError("not an object")
            except (ValueError, OSError):
                self.answer(400, {"error": "bad request"})
                return
            self.answer(*runner.run(job, self.hung_up))

        def hung_up(self) -> bool:
            """The caller closed the connection: the API stopped, or gave the run up."""
            try:
                readable = select.select([self.connection], [], [], 0)[0]
                return bool(readable) and self.connection.recv(1, socket.MSG_PEEK) == b""
            except OSError:
                return True

        def log_message(self, format: str, *args) -> None:  # noqa: A002
            if not self.path.startswith("/health"):
                print(f"{self.address_string()} {format % args}", flush=True)

    server = ThreadingHTTPServer((host, port), Handler)
    server.daemon_threads = True
    return server


def reap(server_pid: int) -> int:
    """PID 1 of the container: collects the orphans that jobs leave behind, until the server ends."""
    signal.signal(signal.SIGTERM, lambda *_: os.kill(server_pid, signal.SIGTERM))
    while True:
        pid, status = os.wait()
        if pid == server_pid:
            return max(0, os.waitstatus_to_exitcode(status))


def main() -> int:
    secret = os.environ.pop("HOOKS_RUNNER_SECRET", "")
    if not is_strong_secret(secret):
        print(
            f"HOOKS_RUNNER_SECRET is not set or is too weak: it needs at least {MIN_SECRET_LENGTH} random "
            "characters (`openssl rand -hex 32`). The runner does not start without it.",
            file=sys.stderr,
        )
        return 1
    if ctypes.CDLL(None, use_errno=True).prctl(PR_SET_DUMPABLE, 0, 0, 0, 0) != 0:
        print("cannot protect the process memory from jobs; not starting", file=sys.stderr)
        return 1
    container = os.getpid() == 1
    if container:
        child = os.fork()  # before any thread exists
        if child:
            return reap(child)
    runner = Runner(
        secret,
        os.environ.get("RUNNER_WORK_DIR", "/work"),
        int(os.environ.get("RUNNER_MAX_JOBS", "10")),
        sweep=container,
    )
    server = make_server(runner, "0.0.0.0", int(os.environ.get("RUNNER_PORT", "8060")))
    print("cerebro-hooks runner listening", flush=True)
    server.serve_forever()
    return 0


if __name__ == "__main__":
    sys.exit(main())
