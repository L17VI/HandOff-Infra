"""Update one dev service from the successful workflow for dev HEAD."""
import fcntl
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import urllib.request

SERVICE = os.environ.get("HANDOFF_SERVICE", "backend")
if SERVICE not in ("frontend", "backend"):
    raise ValueError("Invalid service")
WEB = SERVICE == "frontend"
DIRECTORY = "/opt/handoff/web-dev" if WEB else "/opt/handoff/dev"
KEY = SERVICE.upper() + "_IMAGE"
API = "https://api.github.com/repos/L17VI/HandOff-" + SERVICE.capitalize()
IMAGE = "ghcr.io/l17vi/handoff-" + SERVICE
ENV = Path(".env")
PENDING = Path(".pending")
FAILED = Path(".failed")
STATE = Path(".deployed")
COMPOSE = ["docker", "compose", "-p", "handoff-web-dev" if WEB else "handoff-dev", "--env-file", "/dev/null" if WEB else ".env",
           "-f", "compose.dev.yaml"]


def run(*args, timeout=60, **env):
    return subprocess.check_output(args, timeout=timeout, text=True,
                                   env={**os.environ, **env}).strip()


def api(path):
    with urllib.request.urlopen(API + path, timeout=20) as response:
        return json.load(response)


def candidate():
    sha = api("/commits/dev")["sha"]
    if not re.fullmatch("[a-f0-9]{40}", sha):
        raise ValueError("Invalid commit")
    if STATE.exists() and STATE.read_text().split() == [sha, current()]:
        return None
    runs = api(f"/actions/workflows/{SERVICE}.yml/runs?branch=dev&event=push"
               f"&head_sha={sha}&per_page=1")["workflow_runs"]
    if not runs or runs[0]["conclusion"] != "success":
        return None
    job = runs[0]
    if (job["head_sha"], job["head_branch"], job["event"]) != (sha, "dev", "push"):
        raise ValueError("Unexpected workflow")
    jobs = api(f"/actions/runs/{int(job['id'])}/jobs")["jobs"]
    if not {"verify", "publish"} <= {j["name"] for j in jobs if j["conclusion"] == "success"}:
        return None
    digest = run("docker", "buildx", "imagetools", "inspect", f"{IMAGE}:sha-{sha}",
                 "--format", "{{.Manifest.Digest}}")
    return sha, checked(f"{IMAGE}@{digest}")


def checked(image):
    if not re.fullmatch(re.escape(IMAGE) + r"@sha256:[a-f0-9]{64}", image):
        raise ValueError("Expected pinned image")
    return image


def current():
    if WEB and not ENV.exists():
        return None
    image, = re.findall(rf"^{KEY}=(.*)$", ENV.read_text(), re.M)
    return checked(image)


def save(path, data):
    with tempfile.NamedTemporaryFile(mode="w", dir=".", delete=False) as tmp:
        tmp.write(data)
        tmp.flush()
        os.fsync(tmp.fileno())
    os.replace(tmp.name, path)


def ping():
    if WEB:
        with urllib.request.urlopen("http://127.0.0.1:8082/dev/", timeout=8) as response:
            html = response.read().decode()
        match = re.search(r'src="(/dev/assets/[A-Za-z0-9._-]+[.]js)"', html)
        if not match:
            raise RuntimeError("Missing frontend bundle")
        with urllib.request.urlopen("http://127.0.0.1:8082" + match[1], timeout=8) as response:
            if b"/dev/api/v1" not in response.read():
                raise RuntimeError("Bad frontend bundle")
        return
    with urllib.request.urlopen("http://127.0.0.1:8081/api/v1/ping", timeout=8) as response:
        body = json.load(response)
        if body.get("status") != "UP" or body.get("service") != "handoff-backend":
            raise RuntimeError("Bad backend response")


def verify_running(image):
    container = run(*COMPOSE, "ps", "-q", SERVICE, **{KEY: image})
    actual = run("docker", "inspect", "--format", "{{.Config.Image}}", container)
    if actual != image:
        raise RuntimeError("Running image differs from expected image")
    ping()


def start(image):
    run(*COMPOSE, "up", "-d", "--no-deps", "--no-build", "--pull", "never",
        "--wait", "--wait-timeout", "180", SERVICE, timeout=220, **{KEY: image})
    verify_running(image)
    previous = ENV.read_text() if ENV.exists() else f"{KEY}=\n"
    save(ENV, re.sub(rf"^{KEY}=.*$", KEY + "=" + image, previous, flags=re.M))


def rollback():
    previous, rejected = PENDING.read_text().split()
    print("Rolling back to", checked(previous), flush=True)
    start(previous)
    save(FAILED, checked(rejected))
    PENDING.unlink()


def update():
    if PENDING.exists():
        rollback()
        return
    old = current()
    release = candidate()
    if not release:
        return
    sha, image = release
    if FAILED.exists() and FAILED.read_text() == image:
        print("Rejected image, skipping", image)
        return
    if old != image:
        if old:
            verify_running(old)
            run("docker", "image", "inspect", "--format", "{{.Id}}", old)
        run("docker", "pull", image, timeout=300)
        revision = run("docker", "image", "inspect", "--format",
                       '{{index .Config.Labels "org.opencontainers.image.revision"}}', image)
        if revision != sha:
            raise RuntimeError("Image revision differs from dev HEAD")
        if api("/commits/dev")["sha"] != sha:
            return
        if old:
            save(PENDING, old + " " + image)
            try:
                start(image)
            except Exception:
                rollback()
                raise
            PENDING.unlink()
        else:
            start(image)
    else:
        verify_running(image)
    save(STATE, sha + " " + image)
    print("Verified", sha, image)


if __name__ == "__main__":
    if sys.argv[1:] == ["--check"]:
        print(candidate())
        if not WEB:
            ping()
            print("API UP")
    elif len(sys.argv) == 1:
        os.chdir(DIRECTORY)
        with open(".start.lock", "a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            update()
    else:
        sys.exit("Usage: dev.py [--check]")
