"""Prepare pinned Linux CPython 3.12 dependencies for a fresh FinRun checkout."""
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / ".cache"
LOCKS = {
    "s2-wheels": ROOT / "deploy/requirements-data.lock",
    "s4-agent-wheels": ROOT / "deploy/requirements-history-agent.lock",
    "history-linux-wheels": ROOT / "deploy/requirements-history-sdk-linux-py312.lock",
}
SOURCE = "https://files.pythonhosted.org/packages/cf/a1/693351acd0a9edca4de9153372a65e75398898ea7f8a5c722ab00f464929/jsonpath-0.82.2.tar.gz"
SOURCE_SHA = "d87ef2bcbcded68ee96bc34c1809b69457ecec9b0c4dd471658a12bd391002d1"
BUILDER = "setuptools==84.2.0 --hash=sha256:8cc107ac7a403105dc8d6477664171f36135fab26adf8b5e0edaebc313f39b21"


def requirements(lock):
    rows = {}
    for line in lock.read_text(encoding="utf-8").splitlines():
        if not line or line.startswith("#"):
            continue
        if not re.fullmatch(r"[\w.-]+==[\w.]+(?: --hash=sha256:[a-f0-9]{64})+", line):
            raise ValueError(f"Unsupported lock entry in {lock.name}")
        key = line.split()[0]
        if key in rows:
            raise ValueError(f"Duplicate lock entry for {key}")
        rows[key] = line
    if not rows:
        raise ValueError(f"Empty lock {lock.name}")
    return rows


def missing_wheels(directory, lock):
    """Allow alternate pinned builds, but never two copies of a dependency."""
    remaining = requirements(lock)
    for wheel in sorted(directory.glob("*.whl")):
        if wheel.is_symlink():
            raise ValueError(f"Refusing linked wheel {wheel.name}")
        with wheel.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        match = [key for key, line in remaining.items() if "--hash=sha256:" + digest in line.split()]
        if len(match) != 1:
            raise ValueError(f"Unrecognized or duplicate wheel {wheel.name} in {directory}")
        del remaining[match[0]]
    return remaining


def download(lines, output, work):
    lock = work / "download.txt"
    lock.write_text("\n".join(lines) + "\n", encoding="utf-8")
    subprocess.run([
        sys.executable, "-m", "pip", "download", "--disable-pip-version-check", "--no-deps",
        "--only-binary=:all:", "--require-hashes", "--platform", "manylinux_2_28_x86_64",
        "--platform", "manylinux2014_x86_64", "--platform", "manylinux_2_17_x86_64",
        "--platform", "manylinux1_x86_64", "--implementation", "cp", "--python-version", "312",
        "--abi", "cp312", "--abi", "abi3", "--dest", str(output), "-r", str(lock),
    ], check=True, timeout=600)


def build_jsonpath(work, docker):
    # The release has no published wheel. Build from checked source in a locked,
    # networkless container. Never execute the package's setup.py on the host.
    inputs, output = work / "inputs", work / "built"
    inputs.mkdir()
    output.mkdir()
    download([BUILDER], inputs, work)
    with urllib.request.urlopen(SOURCE, timeout=60) as response:
        raw = response.read(2 << 20)
    if hashlib.sha256(raw).hexdigest() != SOURCE_SHA:
        raise ValueError("jsonpath source hash mismatch")
    (inputs / "jsonpath-0.82.2.tar.gz").write_bytes(raw)
    base = json.loads((ROOT / "deploy/base-image.json").read_bytes())["local_image_id"]
    subprocess.run([
        *docker, "run", "--pull=never", "--rm", "--network", "none", "--read-only",
        "--cap-drop", "ALL", "--security-opt", "no-new-privileges", "--tmpfs", "/tmp:rw,nosuid,size=128m",
        "--mount", f"type=bind,source={inputs},target=/input,readonly",
        "--mount", f"type=bind,source={output},target=/out",
        "--env", "SOURCE_DATE_EPOCH=1704067200", "--env", "PYTHONHASHSEED=0",
        "--env", "PIP_NO_CACHE_DIR=1", "--env", "PIP_NO_INDEX=1", "--env", "PIP_FIND_LINKS=/input",
        base, "python", "-m", "pip", "wheel", "--no-deps", "--wheel-dir", "/out",
        "/input/jsonpath-0.82.2.tar.gz",
    ], check=True, timeout=180)
    wheel = output / "jsonpath-0.82.2-py3-none-any.whl"
    if wheel.is_symlink() or not wheel.is_file():
        raise ValueError("Missing jsonpath wheel")
    return wheel


def prepare(groups, docker):
    CACHE.mkdir(exist_ok=True)
    for group in groups:
        directory, lock = CACHE / group, LOCKS[group]
        directory.mkdir(exist_ok=True)
        pending = missing_wheels(directory, lock)
        with tempfile.TemporaryDirectory(dir=CACHE) as tmp:
            work = Path(tmp)
            source = pending.pop("jsonpath==0.82.2", None)
            if pending:
                download(pending.values(), directory, work)
            if source:
                wheel = build_jsonpath(work, docker)
                if "jsonpath==0.82.2" in missing_wheels(wheel.parent, lock):
                    raise ValueError("Unexpected jsonpath wheel")
                with (directory / wheel.name).open("xb") as target:
                    target.write(wheel.read_bytes())
        if missing_wheels(directory, lock):
            raise ValueError(f"Incomplete wheel set in {directory}")
        print(f"{group}: {len(requirements(lock))} verified")


if __name__ == "__main__":
    endpoint = subprocess.check_output(["docker", "context", "inspect", "--format",
                                        "{{.Endpoints.docker.Host}}"], text=True, timeout=15).strip()
    if not (endpoint.startswith("npipe:////./pipe/") or endpoint == "unix:///var/run/docker.sock"):
        raise SystemExit("Use a local Docker engine")
    prepare(LOCKS, ["docker", "--host", endpoint])
