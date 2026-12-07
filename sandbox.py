"""Run the team's tests in a throwaway Docker container.

The code goes in as a tar stream (nothing on your disk is mounted). The container has:
  no network, a memory and CPU limit, a read-only root, a time limit, and is deleted afterwards.
So code written by the agents can never touch your machine.

The image (python + pytest) is built once, on first use.
"""

import io
import shutil
import subprocess
import tarfile
import tempfile
import uuid
from pathlib import Path

from config import SANDBOX

DOCKERFILE = """FROM python:3.12-slim
COPY ca.crt /tmp/ca.crt
RUN pip install --no-cache-dir --cert /tmp/ca.crt pytest && rm /tmp/ca.crt
"""
HOST_CA = Path("/etc/ssl/certs/ca-certificates.crt")  # lets pip work behind a TLS-inspecting proxy

RUN_SCRIPT = ("mkdir -p /w && tar -x -C /w && cd /w && "
              "PYTHONPATH=/w python -m pytest -q -p no:cacheprovider > /tmp/out.txt 2>&1; code=$?; "
              "tail -n 80 /tmp/out.txt; exit $code")


def docker_available():
    if not shutil.which("docker"):
        return False
    return subprocess.run(["docker", "info"], capture_output=True).returncode == 0


def ensure_image():
    image = SANDBOX["image"]
    if subprocess.run(["docker", "image", "inspect", image], capture_output=True).returncode == 0:
        return
    with tempfile.TemporaryDirectory() as ctx:
        (Path(ctx) / "Dockerfile").write_text(DOCKERFILE)
        ca = HOST_CA.read_bytes() if HOST_CA.exists() else b""
        (Path(ctx) / "ca.crt").write_bytes(ca)
        if not ca:
            (Path(ctx) / "Dockerfile").write_text(DOCKERFILE.replace("--cert /tmp/ca.crt ", ""))
        r = subprocess.run(["docker", "build", "-t", image, ctx], capture_output=True, text=True)
        if r.returncode != 0:
            raise RuntimeError(f"Could not build the test image: {r.stdout[-1500:]}{r.stderr[-1500:]}")


def tar_directory(path):
    """Tar a folder, without .git and caches."""
    buf = io.BytesIO()
    skip = {".git", "__pycache__", ".pytest_cache", "venv", ".venv", "node_modules"}
    with tarfile.open(fileobj=buf, mode="w") as tar:
        for f in Path(path).rglob("*"):
            if f.is_file() and not skip.intersection(f.relative_to(path).parts):
                tar.add(f, arcname=str(f.relative_to(path)))
    return buf.getvalue()


def tar_git_ref(repo, ref):
    """Tar the files of a branch or commit (what was committed, not the working copy)."""
    r = subprocess.run(["git", "archive", "--format=tar", ref], cwd=repo, capture_output=True)
    if r.returncode != 0:
        raise RuntimeError(r.stderr.decode()[-500:])
    return r.stdout


def run_tests(tar_bytes):
    """Returns (passed, output)."""
    if not docker_available():
        return True, "SKIPPED: Docker is not available, so tests were not run. Treat this result with care."
    ensure_image()
    name = f"ai-team-test-{uuid.uuid4().hex[:8]}"
    cmd = ["docker", "run", "--rm", "-i", "--name", name, "--network", "none",
           "--memory", SANDBOX["memory"], "--cpus", str(SANDBOX["cpus"]), "--pids-limit", "256",
           "--read-only", "--tmpfs", "/w:rw,exec,size=200m", "--tmpfs", "/tmp:rw,size=50m",
           "-e", "PYTHONDONTWRITEBYTECODE=1", SANDBOX["image"], "sh", "-c", RUN_SCRIPT]
    try:
        r = subprocess.run(cmd, input=tar_bytes, capture_output=True, timeout=SANDBOX["timeout_seconds"])
    except subprocess.TimeoutExpired:
        subprocess.run(["docker", "kill", name], capture_output=True)
        return False, f"FAILED: tests took longer than {SANDBOX['timeout_seconds']} seconds and were stopped."
    out = (r.stdout + r.stderr).decode(errors="replace").strip()
    if r.returncode == 5:
        return False, "FAILED: no tests found. Put pytest tests in tests/ (files named test_*.py).\n" + out
    return r.returncode == 0, ("PASSED\n" if r.returncode == 0 else "FAILED\n") + out
