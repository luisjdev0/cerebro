"""The runner (runner/runner.py), served on a free port of this host. What only its container
gives (read-only root, no capabilities, its own network) is set in compose.yaml."""

from __future__ import annotations

import importlib.util
import os
import sys
import threading
import time
from pathlib import Path

import httpx
import pytest

pytestmark = pytest.mark.skipif(sys.platform != "linux", reason="the runner runs on Linux")

SECRET = "a-runner-secret-0123456789abcdefghij"
AUTH = {"authorization": f"Bearer {SECRET}"}

spec = importlib.util.spec_from_file_location("cerebro_hooks_runner", Path(__file__).parents[1] / "runner" / "runner.py")
runner_module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(runner_module)


@pytest.fixture()
def runner(tmp_path):
    runner = runner_module.Runner(SECRET, str(tmp_path), max_jobs=2)
    server = runner_module.make_server(runner, "127.0.0.1", 0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    runner.url = f"http://127.0.0.1:{server.server_port}"
    yield runner
    server.shutdown()
    server.server_close()


def run(runner, **job) -> dict:
    body = {"hook_id": "h1", "timeout": 10, **job}
    response = httpx.post(f"{runner.url}/run", json=body, headers=AUTH, timeout=30)
    assert response.status_code == 200, response.text
    return response.json()


def alive(pid: int) -> bool:
    try:
        return Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[0] != "Z"
    except FileNotFoundError:
        return False


def test_a_command_and_its_exit_code(runner):
    result = run(runner, command="echo out; echo err >&2; exit 4")
    assert (result["exit_code"], result["timed_out"], result["output"]) == (4, False, "out\nerr\n")


def test_a_script_with_arguments_in_a_directory_of_its_own(runner, tmp_path):
    result = run(runner, script='echo "$1|$2"; pwd; echo "$HOME"; touch left', args=["a b", "$(id)"])
    first, pwd, home = result["output"].splitlines()
    assert first == "a b|$(id)" and pwd == home and pwd.startswith(str(tmp_path))
    assert os.listdir(tmp_path) == []


def test_the_environment_is_built_from_scratch(runner, monkeypatch):
    monkeypatch.setenv("HOOKS_RUNNER_SECRET", SECRET)
    monkeypatch.setenv("DATABASE_URL", "postgresql://x")
    output = run(runner, command="env", hook_name="n")["output"]
    assert SECRET not in output and "DATABASE_URL" not in output
    names = {line.split("=", 1)[0] for line in output.splitlines()}
    assert names <= {"PATH", "HOME", "TMPDIR", "LANG", "CEREBRO_HOOK_ID", "CEREBRO_HOOK_NAME", "PWD", "SHLVL", "_"}


def test_the_time_limit_kills_the_whole_group(runner):
    started = time.monotonic()
    result = run(runner, command="sleep 60 & echo $!; sleep 60", timeout=1)
    assert result["timed_out"] and time.monotonic() - started < 10
    child = int(result["output"].split()[0])
    time.sleep(0.2)
    assert not alive(child)


def test_a_command_that_leaves_a_child_holding_the_output(runner):
    started = time.monotonic()
    result = run(runner, command="sleep 60 & echo $!")
    assert result["exit_code"] == 0 and not result["timed_out"] and time.monotonic() - started < 5
    time.sleep(0.2)
    assert not alive(int(result["output"]))


def test_closing_the_output_does_not_escape_the_limit(runner):
    result = run(runner, command="exec >&- 2>&-; sleep 60", timeout=1)
    assert result["timed_out"]


def test_the_output_keeps_its_end(runner):
    result = run(runner, command="seq 1 100000", max_output=100)
    assert result["output"].startswith("[... truncated]\n") and result["output"].endswith("100000\n")
    assert len(result["output"]) < 130


def test_a_caller_that_hangs_up_ends_its_job(runner, tmp_path):
    marker = tmp_path / "pid"
    body = {"hook_id": "gone", "timeout": 60, "command": f"echo $$ > {marker}; sleep 60"}
    with pytest.raises(httpx.ReadTimeout):
        httpx.post(f"{runner.url}/run", json=body, headers=AUTH, timeout=1)
    pid = int(marker.read_text())
    for _ in range(50):
        if not alive(pid) and not runner.running:
            break
        time.sleep(0.1)
    assert not alive(pid) and not runner.running


def test_one_job_per_hook_and_a_limit(runner):
    def post(hook_id):
        body = {"hook_id": hook_id, "timeout": 5, "command": "sleep 1"}
        return httpx.post(f"{runner.url}/run", json=body, headers=AUTH, timeout=30).status_code

    held = [threading.Thread(target=post, args=(h,)) for h in ("a", "b")]
    for thread in held:
        thread.start()
    time.sleep(0.3)
    assert post("a") == 409 and post("c") == 429
    for thread in held:
        thread.join()
    assert post("c") == 200


def test_only_with_the_secret(runner):
    job = {"hook_id": "h", "timeout": 5, "command": "true"}
    for headers in ({}, {"authorization": "Bearer wrong"}, {"authorization": SECRET}):
        assert httpx.post(f"{runner.url}/run", json=job, headers=headers).status_code == 401
    assert httpx.get(f"{runner.url}/health").status_code == 200
    assert httpx.get(f"{runner.url}/health", headers=AUTH).status_code == 200
    assert httpx.get(f"{runner.url}/health", headers={"authorization": "Bearer wrong"}).status_code == 401


@pytest.mark.parametrize("job", [{}, {"hook_id": "h", "timeout": 1}, {"hook_id": "h", "timeout": 1, "command": "x", "script": "y"}])
def test_not_a_job(runner, job):
    assert httpx.post(f"{runner.url}/run", json=job, headers=AUTH).status_code == 422


@pytest.mark.parametrize("secret", ["", "short", "change-me-change-me-change-me-change-me", "a" * 64])
def test_refuses_to_start_with_a_weak_secret(monkeypatch, secret):
    monkeypatch.setenv("HOOKS_RUNNER_SECRET", secret)
    assert runner_module.main() == 1
