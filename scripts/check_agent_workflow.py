"""Run controlled S4 tests against packaged Agent code with networking off."""
from __future__ import annotations

import datetime as dt
import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import uuid

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--stage", choices=("S4", "S5", "S6"), default="S4")
    cli = parser.parse_args()
    stage = cli.stage.lower()
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out = ROOT / "artifacts/validation" / (stage + "-agent-workflow-" + stamp)
    out.mkdir(parents=True)
    context = ROOT / ".cache" / (stage + "-agent-test-" + uuid.uuid4().hex)
    (context / "tests/python").mkdir(parents=True)
    (context / "contracts/fixtures").mkdir(parents=True)
    inputs = ["tests/python/test_agent_workflow.py", "contracts/fixtures/tool_metrics_sample.json"]
    if cli.stage in ("S5", "S6"):
        inputs.append("tests/python/test_agent_controls.py")
    if cli.stage == "S6":
        inputs.append("tests/python/test_agent_monitor_context.py")
    for relative in inputs:
        shutil.copyfile(ROOT / relative, context / relative)
    docker = ["docker", "--host", "npipe:////./pipe/dockerDesktopLinuxEngine"] if sys.platform == "win32" else ["docker"]
    record = {"stage": cli.stage, "validation_id": "V-" + cli.stage + "-AGENT-CONTROLLED", "result": "fail", "model_requests": 0, "network": "none"}
    try:
        image = subprocess.run([*docker, "image", "inspect", "finrun-agent:" + stage, "--format", "{{.Id}}"], capture_output=True, check=True, timeout=15).stdout.decode().strip()
        builds = [json.loads(path.read_text(encoding="utf-8")) for path in sorted((ROOT / "artifacts/validation").glob(stage + "-agent-image-*.json"))]
        build = next((item for item in reversed(builds) if item.get("image_id") == image and item.get("result") == "pass" and not item.get("dependencies_only")), None)
        if build is None:
            raise RuntimeError("No successful source manifest matches the packaged Agent image")
        for relative, digest in build["source_sha256"].items():
            if hashlib.sha256((ROOT / relative).read_bytes()).hexdigest() != digest:
                raise RuntimeError("Current source differs from packaged Agent: " + relative)
        record.update(image_id=image, source_sha256=build["source_sha256"], test_sha256=hashlib.sha256((context / "tests/python/test_agent_workflow.py").read_bytes()).hexdigest())
        record["tests_sha256"] = {relative: hashlib.sha256((context / relative).read_bytes()).hexdigest() for relative in inputs if relative.endswith(".py")}
        args = ["run", "--rm", "--pull", "never", "--network", "none", "--read-only", "--cap-drop", "ALL", "--security-opt", "no-new-privileges=true",
                "--memory", "512m", "--pids-limit", "64", "--tmpfs", "/tmp:rw,noexec,nosuid,size=32m", "--mount", f"type=bind,src={context},dst=/workspace,readonly",
                "--workdir", "/workspace", "--entrypoint", "python", image, "-m", "unittest", "discover", "-s", "tests/python", "-p", "test_agent_*.py", "-v"]
        result = subprocess.run([*docker, *args], capture_output=True, timeout=90)
        (out / "stdout.txt").write_bytes(result.stdout)
        (out / "stderr.txt").write_bytes(result.stderr)
        stderr = result.stderr.decode("utf-8", "replace")
        count = re.search(r"Ran (\d+) tests", stderr)
        record.update(exit_code=result.returncode, tests_run=0 if count is None else int(count[1]), skipped=stderr.count(" ... skipped"))
        if result.returncode or record["tests_run"] < (24 if cli.stage in ("S5", "S6") else 17) or record["skipped"]:
            raise RuntimeError("Packaged Agent controlled tests did not all execute successfully")
        record["result"] = "pass"
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
        record["error"] = str(exc)
    (out / "manifest.json").write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"result": record["result"], "tests_run": record.get("tests_run"), "skipped": record.get("skipped"), "evidence": str(out), "error": record.get("error")}, ensure_ascii=False))
    return int(record["result"] != "pass")


if __name__ == "__main__":
    raise SystemExit(main())
