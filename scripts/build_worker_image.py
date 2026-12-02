"""Build S3's stdlib Worker from the inspected local base without registry access.

Only an unstarted, uniquely labelled builder receives allowlisted Python source.
It is committed with a fixed entrypoint and then removed after ownership checks.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import uuid

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    record = {"validation_id": "V-S3-WORKER-IMAGE", "stage": "S3", "result": "fail",
              "checked_at": dt.datetime.now(dt.timezone.utc).isoformat(), "steps": [],
              "source_sha256": {}, "cleanup_complete": False,
              "method": "unstarted labelled builder + source tar + commit; no network/build execution"}
    docker = ["docker"]
    environment = os.environ.copy()
    environment.pop("DOCKER_HOST", None)
    environment.pop("DOCKER_CONTEXT", None)

    def command(arguments: list[str], raw: bytes | None = None) -> str:
        process = subprocess.run([*docker, *arguments], cwd=ROOT, env=environment, input=raw,
                                 capture_output=True, timeout=30)
        result = {"args": arguments, "exit_code": process.returncode,
                  "stdout": process.stdout.decode("utf-8", "replace").strip(),
                  "stderr": process.stderr.decode("utf-8", "replace").strip()}
        record["steps"].append(result)
        if process.returncode:
            raise RuntimeError("Docker operation failed; inspect recorded step")
        return result["stdout"]

    name = None
    build_id = uuid.uuid4().hex
    try:
        endpoint = command(["context", "inspect", "--format", "{{.Endpoints.docker.Host}}"])
        if not (endpoint.startswith("npipe:////./pipe/") or endpoint == "unix:///var/run/docker.sock"):
            raise RuntimeError("Only the selected local Engine is allowed")
        docker = ["docker", "--host", endpoint]
        base = json.loads((ROOT / "deploy/base-image.json").read_text(encoding="utf-8"))
        inspected = json.loads(command(["image", "inspect", base["local_image_id"]]))[0]
        if (inspected["Id"] != base["local_image_id"] or inspected["Os"] != "linux"
                or inspected["Architecture"] != "amd64"):
            raise RuntimeError("Recorded base image content/platform differs")
        record["base_image"] = base
        name = "finrun-worker-image-builder-" + build_id
        builder = command(["container", "create", "--name", name, "--pull", "never",
                           "--label", "io.finrun.project=finrun", "--label", "io.finrun.component=image-builder",
                           "--label", "io.finrun.build_id=" + build_id, "--network", "none",
                           "--cap-drop", "ALL", "--security-opt", "no-new-privileges=true",
                           "--user", "10001:10001", "--memory", "128m", "--pids-limit", "16",
                           base["local_image_id"]])
        buffer = io.BytesIO()
        with tarfile.open(fileobj=buffer, mode="w") as archive:
            for directory in ("opt", "opt/finrun", "opt/finrun/python", "opt/finrun/python/finrun_worker"):
                info = tarfile.TarInfo(directory)
                info.type, info.mode, info.mtime = tarfile.DIRTYPE, 0o755, 0
                archive.addfile(info)
            package_root = ROOT / "python/finrun_worker"
            for source in sorted(package_root.glob("*.py")):
                if source.is_symlink() or not source.resolve().is_relative_to(package_root.resolve()):
                    raise RuntimeError("Source must be ordinary allowlisted package files")
                raw = source.read_bytes()
                record["source_sha256"][source.relative_to(ROOT).as_posix()] = hashlib.sha256(raw).hexdigest()
                info = tarfile.TarInfo("opt/finrun/python/finrun_worker/" + source.name)
                info.size, info.mode, info.mtime = len(raw), 0o644, 0
                archive.addfile(info, io.BytesIO(raw))
        command(["cp", "-", builder + ":/"], buffer.getvalue())
        changes = ["ENV PYTHONPATH=/opt/finrun/python", "ENV PYTHONUNBUFFERED=1", "ENV PYTHONDONTWRITEBYTECODE=1",
                   "ENV TMPDIR=/tmp", "ENV HOME=/tmp", "USER 10001:10001", "WORKDIR /opt/finrun",
                   'ENTRYPOINT ["python","-m","finrun_worker"]', "CMD []"]
        arguments = ["container", "commit"]
        for change in changes:
            arguments += ["--change", change]
        record["image_id"] = command([*arguments, builder, "finrun-worker:s3"])
        record["result"] = "pass"
    except (OSError, ValueError, KeyError, RuntimeError, subprocess.SubprocessError) as exc:
        record["error"] = str(exc)
    finally:
        if name is not None:
            try:
                found = json.loads(command(["container", "inspect", name]))[0]
                labels = found["Config"].get("Labels") or {}
                if (labels.get("io.finrun.project") != "finrun" or labels.get("io.finrun.build_id") != build_id
                        or found["State"]["Running"] or found["State"]["Status"] != "created"):
                    raise RuntimeError("Builder identity/stopped state differs; no removal attempted")
                command(["container", "rm", found["Id"]])
                if command(["container", "ls", "-a", "-q", "--filter", "label=io.finrun.build_id=" + build_id]):
                    raise RuntimeError("Builder removal not confirmed")
                record["cleanup_complete"] = True
            except (OSError, ValueError, KeyError, RuntimeError, subprocess.SubprocessError) as exc:
                record["result"], record["cleanup_error"] = "fail", str(exc)
        stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        path = ROOT / "artifacts/validation" / f"s3-worker-image-{stamp}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps({"result": record["result"], "image_id": record.get("image_id"),
                          "cleanup_complete": record["cleanup_complete"], "evidence": str(path),
                          "error": record.get("error"), "cleanup_error": record.get("cleanup_error")}, ensure_ascii=False))
    return 0 if record["result"] == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())
