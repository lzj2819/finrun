"""Derive one offline controlled-wait fixture image without changing normal tags.

The labelled builder is never started. No registry, model, source endpoint,
project configuration, global Docker setting, or user secret is read or changed.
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
BASE_ID = "sha256:86029ada9b5f37536374e8521bb6116a33af025239a89f2019825a5b6030e548"
NORMAL_TAG = "finrun-tools:s1"
FIXTURE_TAG = "finrun-tools:s5-controlled-wait"
OVERLAY = ROOT / "tests/fixtures/s5_wait_tool_sitecustomize.py"
DESTINATION = "opt/finrun/python/sitecustomize.py"


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    build_id = uuid.uuid4().hex
    name = "finrun-s5-wait-builder-" + build_id
    record = {"validation_id": "V-S5-CONTROLLED-WAIT-IMAGE", "checked_at": dt.datetime.now(dt.timezone.utc).isoformat(),
              "scope": "Offline controlled cancellation fixture; not a normal financial or model result",
              "result": "fail", "base_image_id": BASE_ID, "normal_tag": NORMAL_TAG,
              "fixture_tag": FIXTURE_TAG, "builder_name": name, "build_id": build_id,
              "overlay_path": OVERLAY.relative_to(ROOT).as_posix(), "overlay_destination": DESTINATION,
              "builder_never_started": True, "cleanup_complete": False, "steps": []}
    docker = ["docker"]
    env = os.environ.copy()
    container_id = None
    attempted_create = False

    def command(args: list[str], data: bytes | None = None, *, allow_failure=False) -> str:
        process = subprocess.run([*docker, *args], cwd=ROOT, env=env, input=data, capture_output=True, timeout=30)
        stdout = process.stdout.decode("utf-8", errors="replace").strip()
        stderr = process.stderr.decode("utf-8", errors="replace").strip()
        record["steps"].append({"args": args, "exit_code": process.returncode, "stdout": stdout, "stderr": stderr})
        if process.returncode and not allow_failure:
            raise RuntimeError("DOCKER_OPERATION_FAILED")
        return stdout

    try:
        endpoint = command(["context", "inspect", "--format", "{{.Endpoints.docker.Host}}"])
        if not (endpoint.startswith("npipe:////./pipe/") or endpoint == "unix:///var/run/docker.sock"):
            raise RuntimeError("LOCAL_DOCKER_ENDPOINT_REQUIRED")
        docker = ["docker", "--host", endpoint]
        env.pop("DOCKER_HOST", None)
        env.pop("DOCKER_CONTEXT", None)
        base = json.loads(command(["image", "inspect", "--format", "{{json .}}", BASE_ID]))
        normal_before = command(["image", "inspect", "--format", "{{.Id}}", NORMAL_TAG])
        if base["Id"] != BASE_ID or normal_before != BASE_ID or base["Os"] != "linux" or base["Architecture"] != "amd64":
            raise RuntimeError("FIXED_BASE_ID_OR_PLATFORM_MISMATCH")
        if OVERLAY.is_symlink() or not OVERLAY.resolve().is_relative_to(ROOT):
            raise RuntimeError("OVERLAY_MUST_BE_IN_WORKSPACE")
        overlay = OVERLAY.read_bytes()
        record["overlay_sha256"] = hashlib.sha256(overlay).hexdigest()
        record["base_policy"] = {"entrypoint": base["Config"].get("Entrypoint"), "cmd": base["Config"].get("Cmd"),
                                 "user": base["Config"].get("User"), "env_names": [item.split("=",1)[0] for item in base["Config"].get("Env",[])]}
        attempted_create = True
        container_id = command(["container", "create", "--name", name, "--pull", "never",
            "--label", "io.finrun.project=finrun", "--label", "io.finrun.component=fixture-image-builder",
            "--label", "io.finrun.build_id="+build_id, "--label", "io.finrun.fixture=s5-controlled-wait",
            "--network", "none", "--cap-drop", "ALL", "--security-opt", "no-new-privileges=true",
            "--user", "10001:10001", "--memory", "128m", "--pids-limit", "16", BASE_ID])
        buffer = io.BytesIO()
        with tarfile.open(fileobj=buffer, mode="w") as archive:
            info = tarfile.TarInfo(DESTINATION)
            info.size, info.mode, info.mtime = len(overlay), 0o644, 0
            archive.addfile(info, io.BytesIO(overlay))
        command(["cp", "-", container_id+":/"], buffer.getvalue())
        final_id = command(["container", "commit", container_id, FIXTURE_TAG])
        final = json.loads(command(["image", "inspect", "--format", "{{json .}}", final_id]))
        normal_after = command(["image", "inspect", "--format", "{{.Id}}", NORMAL_TAG])
        if normal_after != normal_before or final["Id"] != final_id or final_id == BASE_ID:
            raise RuntimeError("NORMAL_TAG_CHANGED_OR_FIXTURE_NOT_DISTINCT")
        if final["Config"].get("Entrypoint") != base["Config"].get("Entrypoint") or final["Config"].get("Cmd") != base["Config"].get("Cmd"):
            raise RuntimeError("FIXTURE_ENTRYPOINT_CHANGED")
        if OVERLAY.read_bytes() != overlay:
            raise RuntimeError("OVERLAY_CHANGED_DURING_BUILD")
        record.update(image_id=final_id, normal_tag_before=normal_before, normal_tag_after=normal_after,
                      normal_tag_unchanged=True, result="pass")
    except (OSError, ValueError, KeyError, RuntimeError, subprocess.TimeoutExpired) as error:
        record["error"] = str(error) if isinstance(error, RuntimeError) else type(error).__name__
    finally:
        if attempted_create:
            try:
                found = json.loads(command(["container", "inspect", "--format", "{{json .}}", container_id or name]))
                labels = found["Config"].get("Labels") or {}
                if found["Image"] != BASE_ID or found["State"]["Running"] or found["State"]["Status"] != "created" or labels.get("io.finrun.build_id") != build_id or labels.get("io.finrun.component") != "fixture-image-builder":
                    raise RuntimeError("BUILDER_OWNERSHIP_OR_UNSTARTED_STATE_UNCONFIRMED")
                record["builder_exit_proof"] = {"id": found["Id"], "status": found["State"]["Status"], "running": False,
                                                "started_at": found["State"].get("StartedAt"), "never_started": True}
                command(["container", "rm", found["Id"]])
                remaining = command(["container", "ls", "-a", "-q", "--filter", "label=io.finrun.build_id="+build_id])
                record["cleanup_complete"] = not remaining
                if remaining:
                    raise RuntimeError("BUILDER_REMOVAL_NOT_CONFIRMED")
            except (OSError, ValueError, KeyError, RuntimeError, subprocess.TimeoutExpired) as error:
                record["cleanup_error"] = str(error) if isinstance(error, RuntimeError) else type(error).__name__
                record["result"] = "fail"
        evidence = ROOT / "artifacts/validation" / ("s5-wait-tool-image-"+stamp+".json")
        evidence.parent.mkdir(parents=True, exist_ok=True)
        evidence.write_text(json.dumps(record, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")
        print(json.dumps({key:record.get(key) for key in ("result","image_id","base_image_id","normal_tag_unchanged","cleanup_complete","error","cleanup_error")} | {"evidence":str(evidence.relative_to(ROOT))}, ensure_ascii=False))
    return int(record["result"] != "pass")


if __name__ == "__main__":
    raise SystemExit(main())
