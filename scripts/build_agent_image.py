"""Build the trusted S4 Agent with inspected wheels and no build networking."""
from __future__ import annotations

import argparse
import datetime as dt
from email.parser import BytesParser
import hashlib
import io
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import time
import uuid
import zipfile

ROOT = Path(__file__).resolve().parents[1]


def stage_package_sources(source: Path, destination: Path, record: dict) -> None:
    """Include Python subpackages and the Agent's versioned prompt resources."""
    if not source.is_dir() or source.is_symlink():
        raise RuntimeError("Required Agent package is missing or is a symlink")
    destination.mkdir(parents=True, exist_ok=True)
    for file in sorted(source.rglob("*")):
        if file.is_symlink():
            raise RuntimeError("Source symlinks are not accepted")
        if not file.is_file():
            continue
        relative = file.relative_to(source)
        is_prompt = source.name == "finrun_agent" and relative.parts[0] == "prompts" and file.suffix == ".md"
        if file.suffix != ".py" and not is_prompt:
            continue
        target = destination / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(file, target)
        key = "python/" + source.name + "/" + relative.as_posix()
        record["source_sha256"][key] = hashlib.sha256(file.read_bytes()).hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dependencies-only", action="store_true")
    parser.add_argument("--stage", choices=("S4", "S5", "S6", "HISTORY"), default="S4")
    args = parser.parse_args()
    stage = args.stage.lower()
    record = {"validation_id": "V-" + args.stage + "-AGENT-IMAGE", "stage": args.stage, "result": "fail",
              "checked_at": dt.datetime.now(dt.timezone.utc).isoformat(),
              "dependencies_only": args.dependencies_only, "wheels": [], "source_sha256": {}}
    record["builder_sha256"] = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    context = ROOT / ".cache" / (stage + "-agent-build-" + uuid.uuid4().hex)
    context.mkdir(parents=True)
    try:
        (context / "wheels").mkdir()
        lock, seen = [], set()
        for wheel in sorted((ROOT / ".cache/s4-agent-wheels").glob("*.whl")):
            with zipfile.ZipFile(wheel) as archive:
                metadata_paths = [name for name in archive.namelist() if name.endswith(".dist-info/METADATA")]
                if len(metadata_paths) != 1:
                    raise RuntimeError("Ambiguous wheel identity")
                metadata = BytesParser().parsebytes(archive.read(metadata_paths[0]))
            name, version = metadata["Name"].replace("_", "-").lower(), metadata["Version"]
            if name in seen:
                raise RuntimeError("Duplicate wheel distribution")
            seen.add(name)
            digest = hashlib.sha256(wheel.read_bytes()).hexdigest()
            lock.append(f"{name}=={version} --hash=sha256:{digest}")
            record["wheels"].append({"name": name, "version": version, "filename": wheel.name, "sha256": digest})
            shutil.copyfile(wheel, context / "wheels" / wheel.name)
        required = {}
        for line in (ROOT / "deploy/requirements-agent.txt").read_text().splitlines():
            if line and not line.startswith("#"):
                name, version = line.split("==")
                required[name.split("[", 1)[0].lower()] = version
        resolved = {item["name"]: item["version"] for item in record["wheels"]}
        if not required or any(resolved.get(name) != version for name, version in required.items()):
            raise RuntimeError("Main dependencies differ from the selected versions")
        lock_text = "# Linux amd64 CPython 3.12; complete inspected wheel closure.\n" + "\n".join(sorted(lock)) + "\n"
        lock_name = "requirements-history-agent.lock" if args.stage == "HISTORY" else "requirements-agent.lock"
        lock_path = ROOT / "deploy" / lock_name
        if args.stage == "HISTORY":
            if lock_path.read_text(encoding="utf-8") != lock_text:
                raise RuntimeError("Agent dependency cache differs from the project lock. Run prepare_history_wheels.py")
        else:
            lock_path.write_text(lock_text, encoding="utf-8")
        (context / "requirements-agent.lock").write_text(lock_text, encoding="utf-8")
        record["lock_sha256"] = hashlib.sha256(lock_text.encode()).hexdigest()
        packages = ["finrun_agent", "finrun_worker", "finrun_tools"]
        if args.stage == "HISTORY" and not args.dependencies_only:
            # Keep a first build equivalent to the subsequent history source overlays.
            packages.append("finrun_data")
            (context / "contracts/reference").mkdir(parents=True)
            for path in sorted((ROOT / "contracts/reference").glob("*.json")):
                if path.is_symlink() or not path.is_file():
                    raise RuntimeError("Expected a regular reference file")
                key = path.relative_to(ROOT).as_posix()
                shutil.copyfile(path, context / key)
                record["source_sha256"][key] = hashlib.sha256(path.read_bytes()).hexdigest()
        for package in (() if args.dependencies_only else packages):
            source = ROOT / "python" / package
            destination = context / "python" / package
            stage_package_sources(source, destination, record)
        base = json.loads((ROOT / "deploy/base-image.json").read_text())
        docker = ["docker", "--host", "npipe:////./pipe/dockerDesktopLinuxEngine"] if sys.platform == "win32" else ["docker"]
        inspected = json.loads(subprocess.run([*docker, "image", "inspect", base["local_image_id"]], capture_output=True, check=True, timeout=15).stdout)[0]
        if inspected["Id"] != base["local_image_id"] or inspected["Os"] != "linux" or inspected["Architecture"] != "amd64":
            raise RuntimeError("The fixed base content/platform differs")
        copy_source = "" if args.dependencies_only else "COPY python/ /opt/finrun/python/\n"
        if args.stage == "HISTORY" and not args.dependencies_only:
            copy_source += "COPY contracts/reference/ /opt/finrun/contracts/reference/\n"
        entrypoint = '["python","--version"]' if args.dependencies_only else '["python","-m","finrun_agent"]'
        (context / "Dockerfile").write_text(f'''FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/opt/finrun/python HOME=/tmp LANGSMITH_TRACING=false
WORKDIR /opt/finrun
COPY wheels/ /wheels/
COPY requirements-agent.lock /opt/finrun/requirements-agent.lock
RUN python -m pip install --no-index --find-links=/wheels --require-hashes --no-cache-dir -r requirements-agent.lock && python -m pip check && rm -rf /wheels
{copy_source}USER 10001:10001
ENTRYPOINT {entrypoint}
''', encoding="utf-8")
        tag = ("finrun-agent-deps:" if args.dependencies_only else "finrun-agent:") + stage
        if args.stage == "HISTORY":
            tag += "-" + uuid.uuid4().hex[:12]
        # A local config ID is not a registry manifest digest. Use that verified
        # content directly through create/copy/offline-install/commit; BuildKit
        # otherwise tries to resolve a spurious docker.io/library/sha256 image.
        build_id = uuid.uuid4().hex
        builder = "finrun-agent-image-builder-" + build_id
        install = "import subprocess,shutil; subprocess.run(['python','-m','pip','install','--no-index','--find-links=/wheels','--require-hashes','--no-cache-dir','-r','/opt/finrun/requirements-agent.lock'],check=True); subprocess.run(['python','-m','pip','check'],check=True); shutil.rmtree('/wheels')"
        def command(arguments, *, data=None, timeout=30):
            result = subprocess.run([*docker, *arguments], input=data, capture_output=True, timeout=timeout)
            if result.returncode:
                raise RuntimeError(result.stderr.decode("utf-8", "replace")[:1600] or "Offline image operation failed")
            return result.stdout.decode("utf-8", "replace").strip()
        created = False
        try:
            command(["create", "--name", builder, "--pull", "never", "--label", "io.finrun.project=finrun", "--label", "io.finrun.build_id=" + build_id,
                     "--network", "none", "--cap-drop", "ALL", "--security-opt", "no-new-privileges=true", "--memory", "768m", "--pids-limit", "64",
                     "--user", "0:0", "--entrypoint", "python", base["local_image_id"], "-c", install])
            created = True
            buffer = io.BytesIO()
            with tarfile.open(fileobj=buffer, mode="w") as archive:
                for directory in ("opt", "opt/finrun", "wheels"):
                    info = tarfile.TarInfo(directory)
                    info.type, info.mode = tarfile.DIRTYPE, 0o755
                    archive.addfile(info)
                for file in sorted(context.rglob("*")):
                    if not file.is_file() or file.name == "Dockerfile":
                        continue
                    relative = file.relative_to(context).as_posix()
                    destination = relative if relative.startswith("wheels/") else "opt/finrun/" + relative
                    info = tarfile.TarInfo(destination)
                    raw = file.read_bytes()
                    info.size, info.mode = len(raw), 0o644
                    archive.addfile(info, io.BytesIO(raw))
            # Docker Desktop cold archive transfer can exceed the generic
            # 30-second control-command bound. This is a build-only copy,
            # independent of tests and the production Agent's active budget.
            archive_bytes = buffer.getvalue()
            record["copy_archive_bytes"] = len(archive_bytes)
            record["copy_timeout_seconds"] = 90
            copy_started = time.monotonic()
            command(["cp", "-", builder + ":/"], data=archive_bytes, timeout=90)
            record["copy_elapsed_seconds"] = round(time.monotonic() - copy_started, 3)
            record["install_output"] = command(["start", "-a", builder], timeout=180)
            state = json.loads(command(["inspect", builder]))[0]
            if state["State"]["Running"] or state["State"]["ExitCode"] != 0:
                raise RuntimeError("Offline dependency installation failed")
            changes = ["ENV PYTHONUNBUFFERED=1", "ENV PYTHONDONTWRITEBYTECODE=1", "ENV PYTHONPATH=/opt/finrun/python", "ENV HOME=/tmp", "ENV LANGSMITH_TRACING=false",
                       "WORKDIR /opt/finrun", "USER 10001:10001", "ENTRYPOINT " + entrypoint, "CMD []"]
            arguments = ["commit"]
            for change in changes:
                arguments += ["--change", change]
            command([*arguments, builder, tag], timeout=180)
            record["build_method"] = "verified local config ID + labelled network-none offline wheel installer + commit"
        finally:
            if created:
                found = json.loads(command(["inspect", builder]))[0]
                if (found["Config"].get("Labels") or {}).get("io.finrun.build_id") != build_id:
                    raise RuntimeError("Builder ownership differs; cleanup refused")
                if found["State"]["Running"]:
                    command(["stop", "--time", "10", builder])
                found = json.loads(command(["inspect", builder]))[0]
                if found["State"]["Running"]:
                    raise RuntimeError("Builder exit not proven")
                command(["rm", builder])
                record["cleanup_complete"] = True
        record["image_id"] = subprocess.run([*docker, "image", "inspect", tag, "--format", "{{.Id}}"], capture_output=True, check=True, timeout=15).stdout.decode().strip()
        record["result"] = "pass"
    except (OSError, ValueError, RuntimeError, KeyError, subprocess.SubprocessError) as exc:
        record["error"] = str(exc)
    path = ROOT / "artifacts/validation" / (stage + "-agent-image-" + dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ") + ".json")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"result": record["result"], "evidence": str(path), "image_id": record.get("image_id"), "error": record.get("error")}, ensure_ascii=False))
    return int(record["result"] != "pass")


if __name__ == "__main__":
    raise SystemExit(main())
