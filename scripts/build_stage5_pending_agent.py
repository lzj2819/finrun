"""Build the separate, offline S5 unknown-model-outcome validation image."""
from __future__ import annotations

import datetime as dt
import hashlib
import io
import json
import os
from pathlib import Path
import re
import subprocess
import tarfile
import uuid

ROOT = Path(__file__).resolve().parents[1]
DOCKER = ["docker", "--host", "npipe:////./pipe/dockerDesktopLinuxEngine"] if os.name == "nt" else ["docker"]
TAG = "finrun-agent:s5-controlled-model_pending"
UNCHANGED = ("finrun-agent:s5", "finrun-agent:s5-controlled-model_saved", "finrun-agent:s5-controlled-candidate_saved", "finrun-agent:s5-controlled-graph_done")


def main() -> int:
    record = {"stage": "S5", "validation_id": "V-S5-PENDING-MODEL-IMAGE", "result": "fail", "profile": "model_pending", "tag": TAG,
              "external_model_calls": 0, "cleanup_complete": False, "scope": "validation-only model double; hold after model_begin and before response/model_finish"}
    environment = {key: value for key, value in os.environ.items() if not key.startswith(("DEEPSEEK_", "FINRUN_"))}

    def command(args, data=None, timeout=40):
        result = subprocess.run([*DOCKER, *args], input=data, capture_output=True, timeout=timeout, env=environment)
        if result.returncode:
            raise RuntimeError("PENDING_IMAGE_DOCKER_OPERATION_FAILED")
        return result.stdout.decode("utf-8").strip()

    uid = uuid.uuid4().hex
    name = "finrun-s5-pending-builder-" + uid
    created = False
    try:
        prior = {tag: command(["image", "inspect", tag, "--format", "{{.Id}}"] ) for tag in UNCHANGED}
        base_id = prior["finrun-agent:s5"]
        platform = command(["image", "inspect", base_id, "--format", "{{.Os}}/{{.Architecture}}"])
        if not re.fullmatch(r"sha256:[a-f0-9]{64}", base_id) or platform != "linux/amd64":
            raise RuntimeError("PENDING_BASE_PLATFORM_INVALID")
        manifests = [json.loads(path.read_text("utf8")) for path in sorted((ROOT / "artifacts/validation").glob("s5-agent-image-*.json"))]
        manifest = next((item for item in reversed(manifests) if item.get("result") == "pass" and item.get("image_id") == base_id), None)
        if manifest is None:
            raise RuntimeError("PENDING_BASE_SOURCE_MANIFEST_MISSING")
        record.update(base_image_id=base_id, base_source_sha256=manifest["source_sha256"], unchanged_image_ids=prior)
        template = (ROOT / "tests/fixtures/s5_sitecustomize.py").read_bytes()
        extension = (ROOT / "tests/fixtures/s5_pending_sitecustomize.py").read_bytes()
        raw = template.replace(b'"__FINRUN_PROFILE__"', b'"model_pending"') + b"\n\n" + extension
        record.update(template_sha256=hashlib.sha256(template).hexdigest(), extension_sha256=hashlib.sha256(extension).hexdigest(), sitecustomize_sha256=hashlib.sha256(raw).hexdigest())
        record["last_step"] = "create_unstarted_builder"
        ident = command(["create", "--name", name, "--pull", "never", "--label", "io.finrun.project=finrun", "--label", "io.finrun.component=controlled-image-builder",
                         "--label", "io.finrun.build_id=" + uid, "--network", "none", "--cap-drop", "ALL", "--security-opt", "no-new-privileges=true",
                         "--user", "10001:10001", "--entrypoint", "python", base_id, "-c", "pass"])
        created = True
        archive = io.BytesIO()
        with tarfile.open(fileobj=archive, mode="w") as tar:
            info = tarfile.TarInfo("opt/finrun/python/sitecustomize.py")
            info.size, info.mode, info.mtime = len(raw), 0o644, 0
            tar.addfile(info, io.BytesIO(raw))
        record["last_step"] = "copy_single_controlled_overlay"
        command(["cp", "-", ident + ":/"], archive.getvalue())
        record["last_step"] = "commit_controlled_image"
        image_id = command(["commit", "--change", 'ENTRYPOINT ["python","-m","finrun_agent"]', "--change", "CMD []",
                            "--change", "LABEL io.finrun.controlled_model=true", "--change", "LABEL io.finrun.controlled_profile=model_pending", ident, TAG], timeout=180)
        if not re.fullmatch(r"sha256:[a-f0-9]{64}", image_id):
            raise RuntimeError("PENDING_IMAGE_CONTENT_ID_MISSING")
        record["image_id"] = image_id
        after = {tag: command(["image", "inspect", tag, "--format", "{{.Id}}"]) for tag in UNCHANGED}
        if after != prior or (ROOT / "tests/fixtures/s5_sitecustomize.py").read_bytes() != template:
            raise RuntimeError("PENDING_EXISTING_IMAGES_OR_TEMPLATE_CHANGED")
        record["existing_images_and_template_unchanged"] = True
        record["result"] = "pass"
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
        record["error_code"] = str(exc) if isinstance(exc, RuntimeError) else type(exc).__name__
    finally:
        if created:
            try:
                found = json.loads(command(["inspect", "--format", '{"id":{{json .Id}},"state":{{json .State}},"labels":{{json .Config.Labels}}}', name]))
                if found["labels"].get("io.finrun.build_id") != uid or found["state"]["Status"] != "created" or found["state"]["Running"]:
                    raise RuntimeError("PENDING_BUILDER_OWNERSHIP_OR_STATE_MISMATCH")
                command(["rm", found["id"]])
                if command(["ps", "-aq", "--filter", "label=io.finrun.build_id=" + uid]):
                    raise RuntimeError("PENDING_BUILDER_REMOVAL_UNCONFIRMED")
                record["cleanup_complete"] = True
            except (OSError, ValueError, RuntimeError, subprocess.SubprocessError):
                record.update(result="fail", error_code="PENDING_BUILDER_CLEANUP_UNCONFIRMED")
    path = ROOT / "artifacts/validation" / ("s5-pending-image-" + dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ") + ".json")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(record, indent=2) + "\n", "utf8")
    print(json.dumps({key: record.get(key) for key in ("result", "tag", "image_id", "cleanup_complete", "error_code")} | {"evidence": str(path)}, ensure_ascii=False))
    return int(record["result"] != "pass")


if __name__ == "__main__":
    raise SystemExit(main())
