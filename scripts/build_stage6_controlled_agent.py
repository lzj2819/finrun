"""Build and verify one explicit S6 no-external-model image, never a production tag."""
from __future__ import annotations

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
TAG = "finrun-agent:s6-controlled"
DOCKER = ["docker", "--host", "npipe:////./pipe/dockerDesktopLinuxEngine"] if os.name == "nt" else ["docker"]

PROBE = r'''
import asyncio,hashlib,json,pathlib,sys,time
from finrun_agent import model
from finrun_agent.reports import build_evidence,validate_claims
from finrun_tools.metrics import calculate
payload=json.loads(sys.stdin.buffer.read(262145))
if len(payload['snapshot'])!=5:raise ValueError('controlled fixture shape')
for relative,expected in payload['source_sha256'].items():
    if hashlib.sha256((pathlib.Path('/opt/finrun')/relative).read_bytes()).hexdigest()!=expected:
        raise ValueError('base production source differs')
if hashlib.sha256(pathlib.Path('/opt/finrun/python/sitecustomize.py').read_bytes()).hexdigest()!=payload['overlay_sha256']:
    raise ValueError('controlled overlay differs')
class NoKeyConfig:
    model='controlled-config-model'
    @property
    def api_key(self):raise AssertionError('must not read key')
evidence=build_evidence(payload['snapshot'],calculate(payload['snapshot']))
async def verify():
    if 'openai' in sys.modules:raise AssertionError('SDK imported')
    client=model.DeepSeekModel(NoKeyConfig())
    if hasattr(client,'_client'):raise AssertionError('SDK client constructed')
    request={'messages':[{'role':'user','content':'Current evidence: '+json.dumps({'evidence':evidence})}]}
    started=time.monotonic()
    decision=await client.complete({**request,'tools':[]})
    explanation=await client.complete(request)
    elapsed=time.monotonic()-started
    stop=json.loads(decision['message']['content'])
    claims=json.loads(explanation['message']['content'])
    if stop['decision']!='stop' or len(stop['evidence_ids'])!=3:raise AssertionError('fixed stop')
    validated=validate_claims(claims,evidence)
    if len(validated)!=3 or any(item['kind']!='observation' for item in validated):raise AssertionError('three exact claims')
    if elapsed>=2:raise AssertionError('unexpected delay')
    await client.close()
    if 'openai' in sys.modules:raise AssertionError('SDK imported after completion')
    return {'result':'pass','checks':8,'model':explanation['model'],'observations':len(validated),
            'sdk_imported':False,'sdk_client_created':False,'key_read':False,'external_model_calls':0,
            'controlled_calls':2,'call_elapsed_seconds':elapsed}
print('FINRUN_S6_CONTROLLED='+json.dumps(asyncio.run(verify()),sort_keys=True))
'''


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    environment = {key: value for key, value in os.environ.items() if not key.startswith(("DEEPSEEK_", "FINRUN_"))}
    uid = uuid.uuid4().hex
    builder_name, probe_name = "finrun-s6-controlled-builder-" + uid, "finrun-s6-controlled-probe-" + uid
    record = {"stage": "S6", "validation_id": "V-S6-CONTROLLED-AGENT", "result": "fail",
              "checked_at": dt.datetime.now(dt.timezone.utc).isoformat(), "tag": TAG, "external_model_calls": 0,
              "scope": "explicit fixed-stop/three-evidence-claims model double, not live-model or financial-source proof",
              "cleanup_complete": False, "resources": [], "source_sha256": {}}
    base_id, builder_id = None, None

    def command(arguments, data=None, timeout=40):
        result = subprocess.run([*DOCKER, *arguments], input=data, capture_output=True, env=environment, timeout=timeout)
        if result.returncode:
            raise RuntimeError("CONTROLLED_IMAGE_OPERATION_FAILED")
        return result.stdout.decode("utf-8").strip()

    try:
        base_id, platform, arch = command(["image", "inspect", "finrun-agent:s6", "--format", "{{.Id}}|{{.Os}}|{{.Architecture}}"]).split("|")
        if not re.fullmatch(r"sha256:[a-f0-9]{64}", base_id) or platform != "linux" or arch != "amd64":
            raise RuntimeError("CONTROLLED_BASE_PLATFORM_INVALID")
        manifests = [json.loads(p.read_text("utf-8")) for p in sorted((ROOT / "artifacts/validation").glob("s6-agent-image-*.json"))]
        manifest = next((item for item in reversed(manifests) if item.get("result") == "pass" and item.get("image_id") == base_id and not item.get("dependencies_only")), None)
        if manifest is None:
            raise RuntimeError("CONTROLLED_BASE_MANIFEST_MISSING")
        for relative, expected in manifest["source_sha256"].items():
            if hashlib.sha256((ROOT / relative).read_bytes()).hexdigest() != expected:
                raise RuntimeError("CONTROLLED_BASE_SOURCE_CHANGED")
        record.update(base_image_id=base_id, base_source_sha256=manifest["source_sha256"])
        path = ROOT / "tests/fixtures/s6_sitecustomize.py"
        overlay = path.read_bytes()
        overlay_sha = hashlib.sha256(overlay).hexdigest()
        record["source_sha256"] = {path.relative_to(ROOT).as_posix(): overlay_sha,
                                    "scripts/build_stage6_controlled_agent.py": hashlib.sha256(Path(__file__).read_bytes()).hexdigest()}
        builder_id = command(["create", "--name", builder_name, "--pull", "never", "--label", "io.finrun.project=finrun",
                              "--label", "io.finrun.validation.id=" + uid, "--label", "io.finrun.component=controlled-image-builder",
                              "--network", "none", "--cap-drop", "ALL", "--security-opt", "no-new-privileges=true",
                              "--user", "10001:10001", "--entrypoint", "python", base_id, "-c", "pass"])
        record["resources"].append({"kind": "unstarted_builder", "id": builder_id, "name": builder_name})
        buffer = io.BytesIO()
        with tarfile.open(fileobj=buffer, mode="w") as archive:
            info = tarfile.TarInfo("opt/finrun/python/sitecustomize.py")
            info.size, info.mode, info.mtime = len(overlay), 0o644, 0
            archive.addfile(info, io.BytesIO(overlay))
        command(["cp", "-", builder_id + ":/"], data=buffer.getvalue())
        image_id = command(["commit", "--change", 'ENTRYPOINT ["python","-m","finrun_agent"]', "--change", "CMD []",
                            "--change", "LABEL io.finrun.controlled_model=true", "--change", "LABEL io.finrun.controlled_profile=monitor",
                            builder_id, TAG], timeout=120)
        if not re.fullmatch(r"sha256:[a-f0-9]{64}", image_id):
            raise RuntimeError("CONTROLLED_CONTENT_ID_MISSING")
        record["image_id"] = image_id
        payload = {"snapshot": json.loads((ROOT / "contracts/fixtures/tool_metrics_sample.json").read_text("utf-8"))["snapshot"],
                   "source_sha256": manifest["source_sha256"], "overlay_sha256": overlay_sha}
        output = command(["run", "--rm", "--pull", "never", "-i", "--name", probe_name,
                          "--label", "io.finrun.project=finrun", "--label", "io.finrun.validation.id=" + uid,
                          "--network", "none", "--read-only", "--cap-drop", "ALL", "--security-opt", "no-new-privileges=true",
                          "--memory", "256m", "--pids-limit", "64", "--tmpfs", "/tmp:rw,nosuid,nodev,noexec,size=16m",
                          "--entrypoint", "python", image_id, "-c", PROBE],
                         data=json.dumps(payload).encode("utf-8"), timeout=20)
        marker = "FINRUN_S6_CONTROLLED="
        lines = [line[len(marker):] for line in output.splitlines() if line.startswith(marker)]
        if len(lines) != 1:
            raise RuntimeError("CONTROLLED_VERIFICATION_MISSING")
        record["verification"] = json.loads(lines[0])
        if record["verification"].get("result") != "pass" or record["verification"].get("external_model_calls") != 0:
            raise RuntimeError("CONTROLLED_VERIFICATION_FAILED")
        record["probe_exit_confirmed"] = True
        record["result"] = "pass"
    except (OSError, ValueError, KeyError, RuntimeError, subprocess.SubprocessError) as exc:
        record["error_code"] = str(exc) if isinstance(exc, RuntimeError) else type(exc).__name__
    finally:
        try:
            found = command(["ps", "-aq", "--filter", "label=io.finrun.validation.id=" + uid]).split()
            for ident in found:
                info = json.loads(command(["inspect", ident]))[0]
                labels = info["Config"].get("Labels") or {}
                name = info["Name"].lstrip("/")
                if (labels.get("io.finrun.validation.id") != uid or labels.get("io.finrun.project") != "finrun"
                        or name not in (builder_name, probe_name)
                        or info["Image"] not in (base_id, record.get("image_id"))):
                    raise RuntimeError("CONTROLLED_CLEANUP_OWNERSHIP_MISMATCH")
                if name == builder_name and (info["State"]["Running"] or info["State"]["Status"] != "created"):
                    raise RuntimeError("CONTROLLED_BUILDER_WAS_STARTED")
                if info["State"]["Running"]:
                    command(["stop", "--time", "1", ident], timeout=10)
                    info = json.loads(command(["inspect", ident]))[0]
                if info["State"]["Running"]:
                    raise RuntimeError("CONTROLLED_EXIT_UNCONFIRMED")
                if name == builder_name:
                    record["builder_never_started"] = True
                command(["rm", ident])
            record["remaining_validation_containers"] = command(["ps", "-aq", "--filter", "label=io.finrun.validation.id=" + uid]).split()
            record["normal_tag_unchanged"] = base_id == command(["image", "inspect", "finrun-agent:s6", "--format", "{{.Id}}"])
            record["cleanup_complete"] = not record["remaining_validation_containers"]
            if not record["cleanup_complete"] or not record["normal_tag_unchanged"]:
                raise RuntimeError("CONTROLLED_CLEANUP_OR_BASE_TAG_MISMATCH")
        except (OSError, ValueError, KeyError, RuntimeError, subprocess.SubprocessError) as exc:
            record.update(result="fail", cleanup_error=str(exc) if isinstance(exc, RuntimeError) else type(exc).__name__)
    path = ROOT / "artifacts/validation" / ("s6-controlled-agent-" + dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ") + ".json")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"result": record["result"], "image_id": record.get("image_id"), "evidence": str(path),
                      "cleanup_complete": record["cleanup_complete"], "error_code": record.get("error_code"),
                      "cleanup_error": record.get("cleanup_error")}, ensure_ascii=False))
    return int(record["result"] != "pass")


if __name__ == "__main__":
    raise SystemExit(main())
