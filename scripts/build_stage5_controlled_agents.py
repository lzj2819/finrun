"""Build three explicit S5 fault derivatives without changing production code."""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import io
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tarfile
import uuid

ROOT = Path(__file__).resolve().parents[1]
PROFILES = ("model_saved", "candidate_saved", "graph_done")
DOCKER = ["docker", "--host", "npipe:////./pipe/dockerDesktopLinuxEngine"] if os.name == "nt" else ["docker"]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--profile", choices=(*PROFILES, "all"), default="all")
    cli = parser.parse_args()
    profile_list = PROFILES if cli.profile == "all" else (cli.profile,)
    record = {"stage": "S5", "validation_id": "V-S5-CONTROLLED-IMAGES", "result": "fail", "external_model_calls": 0,
              "scope": "three explicit validation-only fault overlays; deterministic model double, never production reports", "profiles": []}
    environment = {key: value for key, value in os.environ.items() if not key.startswith(("DEEPSEEK_", "FINRUN_"))}

    def command(args, data=None, timeout=40):
        result = subprocess.run([*DOCKER, *args], input=data, capture_output=True, timeout=timeout, env=environment)
        if result.returncode:
            raise RuntimeError("CONTROLLED_IMAGE_DOCKER_OPERATION_FAILED")
        return result.stdout.decode("utf-8").strip()

    try:
        base = command(["image", "inspect", "finrun-agent:s5", "--format", "{{.Id}}|{{.Os}}|{{.Architecture}}"])
        base_id, platform, arch = base.split("|")
        if not re.fullmatch(r"sha256:[a-f0-9]{64}", base_id) or platform != "linux" or arch != "amd64":
            raise RuntimeError("CONTROLLED_BASE_PLATFORM_INVALID")
        manifests = [json.loads(path.read_text("utf8")) for path in sorted((ROOT / "artifacts/validation").glob("s5-agent-image-*.json"))]
        manifest = next((item for item in reversed(manifests) if item.get("result") == "pass" and item.get("image_id") == base_id), None)
        if manifest is None:
            raise RuntimeError("CONTROLLED_BASE_SOURCE_MANIFEST_MISSING")
        record["base_image_id"] = base_id
        record["base_source_sha256"] = manifest["source_sha256"]
        template = (ROOT / "tests/fixtures/s5_sitecustomize.py").read_bytes()
        record["template_sha256"] = hashlib.sha256(template).hexdigest()
        for profile in profile_list:
            uid = uuid.uuid4().hex
            name = "finrun-s5-controlled-builder-" + uid
            entry = {"profile": profile, "result": "fail", "cleanup_complete": False}
            record["profiles"].append(entry)
            raw = template.replace(b'"__FINRUN_PROFILE__"', json.dumps(profile).encode("ascii"))
            entry["sitecustomize_sha256"] = hashlib.sha256(raw).hexdigest()
            tag = "finrun-agent:s5-controlled-" + profile
            try:
                entry["last_step"] = "create_unstarted_builder"
                ident = command(["create", "--name", name, "--pull", "never", "--label", "io.finrun.project=finrun", "--label", "io.finrun.component=controlled-image-builder",
                                 "--label", "io.finrun.build_id=" + uid, "--network", "none", "--cap-drop", "ALL", "--security-opt", "no-new-privileges=true",
                                 "--user", "10001:10001", "--entrypoint", "python", base_id, "-c", "pass"])
                archive = io.BytesIO()
                with tarfile.open(fileobj=archive, mode="w") as tar:
                    info = tarfile.TarInfo("opt/finrun/python/sitecustomize.py")
                    info.size, info.mode, info.mtime = len(raw), 0o644, 0
                    tar.addfile(info, io.BytesIO(raw))
                entry["last_step"] = "copy_single_controlled_overlay"
                command(["cp", "-", ident + ":/"], data=archive.getvalue())
                entry["last_step"] = "commit_controlled_image"
                image = command(["commit", "--change", 'ENTRYPOINT ["python","-m","finrun_agent"]', "--change", "CMD []",
                                 "--change", "LABEL io.finrun.controlled_model=true", "--change", "LABEL io.finrun.controlled_profile=" + profile, ident, tag], timeout=180)
                if not re.fullmatch(r"sha256:[a-f0-9]{64}", image):
                    raise RuntimeError("CONTROLLED_IMAGE_CONTENT_ID_MISSING")
                entry.update(result="pass", image_id=image, tag=tag)
            finally:
                # Only own unstarted builder, and never recursively delete any
                # host path or touch the production image/tag.
                found = json.loads(command(["inspect", "--format", '{"id":{{json .Id}},"state":{{json .State}},"labels":{{json .Config.Labels}}}', name]))
                if found["labels"].get("io.finrun.build_id") != uid or found["state"]["Status"] != "created" or found["state"]["Running"]:
                    raise RuntimeError("CONTROLLED_BUILDER_OWNERSHIP_OR_STATE_MISMATCH")
                command(["rm", found["id"]])
                if command(["ps", "-aq", "--filter", "label=io.finrun.build_id=" + uid]):
                    raise RuntimeError("CONTROLLED_BUILDER_REMOVAL_UNCONFIRMED")
                entry["cleanup_complete"] = True
        record["result"] = "pass"
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
        # No commands, stdin, configuration, keys or database credentials in logs.
        record["error_code"] = str(exc) if isinstance(exc, RuntimeError) else type(exc).__name__
    target = ROOT / "artifacts/validation" / ("s5-controlled-images-" + dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ") + ".json")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(record, indent=2) + "\n", "utf8")
    print(json.dumps({"result": record["result"], "evidence": str(target), "profiles": [{key: item.get(key) for key in ("profile", "tag", "image_id", "cleanup_complete")} for item in record["profiles"]], "error_code": record.get("error_code")}, ensure_ascii=False))
    return int(record["result"] != "pass")


if __name__ == "__main__":
    raise SystemExit(main())
