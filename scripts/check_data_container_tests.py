"""Run staged, controlled tests in the immutable data image without changing it."""
from __future__ import annotations

import argparse
import ast
import base64
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import uuid

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

BOOTSTRAP = r'''
import base64,hashlib,importlib,io,json,os,pathlib,sys,unittest
payload=json.loads(sys.stdin.buffer.read(2*1024*1024+1))
root=pathlib.Path('/tmp/finrun/tests/python')
root.mkdir(parents=True,exist_ok=False)
for name,encoded in payload['files'].items():
    if name not in {'test_data_operations.py','test_data_sources.py','test_data_selection.py','test_data_normalization.py','test_data_monitoring.py'}:
        raise ValueError('Unregistered test file')
    raw=base64.b64decode(encoded,validate=True)
    if len(raw)>262144:
        raise ValueError('Test file byte limit exceeded')
    (root/name).write_bytes(raw)
for name,encoded in payload.get('fixtures',{}).items():
    if name!='monitor_sample_versions.json':
        raise ValueError('Unregistered controlled fixture')
    raw=base64.b64decode(encoded,validate=True)
    if len(raw)>262144:
        raise ValueError('Controlled fixture byte limit exceeded')
    fixture_root=pathlib.Path('/tmp/finrun/contracts/fixtures')
    fixture_root.mkdir(parents=True,exist_ok=True)
    (fixture_root/name).write_bytes(raw)
code_hashes={}
for module_name,expected in payload['production_sha256'].items():
    module=importlib.import_module(module_name)
    actual=hashlib.sha256(pathlib.Path(module.__file__).read_bytes()).hexdigest()
    code_hashes[module_name]=actual
    if actual!=expected:
        raise ValueError('Image production module differs from recorded host source: '+module_name)
sys.path.insert(0,str(root))
suite=unittest.TestLoader().discover(str(root),pattern=payload['pattern'])
runner=unittest.TextTestRunner(stream=sys.stderr,verbosity=2)
result=runner.run(suite)
report={'python':sys.version,'uid':os.getuid(),'tests_run':result.testsRun,
        'failures':len(result.failures),'errors':len(result.errors),'skipped':len(result.skipped),
        'expected_failures':len(result.expectedFailures),'unexpected_successes':len(result.unexpectedSuccesses),
        'production_sha256':code_hashes,'result':'pass' if result.wasSuccessful() else 'fail'}
print('FINRUN_DATA_CONTAINER_TEST_RESULT='+json.dumps(report,sort_keys=True))
raise SystemExit(0 if result.wasSuccessful() and result.testsRun==payload['expected_tests'] and not result.skipped else 1)
'''


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--image")
    parser.add_argument("--stage", choices=("S2", "S6"), default="S2")
    parser.add_argument("--suite", choices=("operations", "all"), default="operations")
    args = parser.parse_args()
    args.image = args.image or "finrun-data:" + args.stage.lower()
    root = Path(__file__).resolve().parent.parent
    env = os.environ.copy()
    validation_id = str(uuid.uuid4())
    label = f"io.finrun.validation.id={validation_id}"
    name = "finrun-data-tests-" + validation_id
    record = {"validation_id": f"V-{args.stage}-DATA-CONTAINER-TESTS", "stage": args.stage, "suite": args.suite,
              "checked_at": dt.datetime.now(dt.timezone.utc).isoformat(), "result": "blocked",
              "scope": "controlled unit/ASGI tests inside production Linux image; network disabled; no live-source proof",
              "container_name": name, "container_label": label, "steps": [], "cleanup_complete": False}
    docker = None
    image_id = None

    def execute(argv, timeout=20, input_bytes=None, check=True):
        try:
            result = subprocess.run(argv, cwd=root, env=env, input=input_bytes, capture_output=True, timeout=timeout)
            step = {"command": argv, "exit_code": result.returncode,
                    "stdout": result.stdout.decode("utf-8", errors="replace"),
                    "stderr": result.stderr.decode("utf-8", errors="replace")}
            record["steps"].append(step)
            if check and result.returncode:
                raise RuntimeError("Validation command failed; see recorded output")
            return step
        except (OSError, subprocess.TimeoutExpired) as exc:
            step = {"command": argv, "error": type(exc).__name__}
            if isinstance(exc, subprocess.TimeoutExpired):
                step.update(stdout=(exc.stdout or b"").decode("utf-8", errors="replace"),
                            stderr=(exc.stderr or b"").decode("utf-8", errors="replace"))
            record["steps"].append(step)
            raise RuntimeError("Validation command unavailable or timed out") from exc

    try:
        endpoint = execute(["docker", "context", "inspect", "--format", "{{.Endpoints.docker.Host}}"])["stdout"].strip()
        if not (endpoint.startswith("npipe:////./pipe/") or endpoint == "unix:///var/run/docker.sock"):
            raise RuntimeError("Only the checked local Docker endpoint is supported")
        env.pop("DOCKER_HOST", None)
        env.pop("DOCKER_CONTEXT", None)
        docker = ["docker", "--host", endpoint]
        server = json.loads(execute([*docker, "version", "--format", "{{json .Server}}"])["stdout"])
        if server.get("Os") != "linux":
            raise RuntimeError("Ready Linux Engine required")
        info = json.loads(execute([*docker, "image", "inspect", args.image])["stdout"])[0]
        image_id = info["Id"]
        if info.get("Os") != "linux":
            raise RuntimeError("Linux image required")
        record.update(result="fail", image_id=image_id, image_reference=args.image, server=server)
        files = [root / "tests/python/test_data_operations.py"]
        production = ["finrun_data.operations", "finrun_data.app", "finrun_data.__main__", "finrun_data.errors"]
        if args.suite == "all":
            files = [root / "tests/python" / name for name in (
                "test_data_operations.py", "test_data_sources.py", "test_data_selection.py", "test_data_normalization.py")]
            production.extend(["finrun_data.sources", "finrun_data.selection", "finrun_data.normalization"])
            if args.stage == "S6":
                files.append(root / "tests/python/test_data_monitoring.py")
                production.append("finrun_data.monitor_samples")
        expected = 0
        for path in files:
            tree = ast.parse(path.read_text(encoding="utf-8"))
            expected += sum(isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test_")
                            for cls in tree.body if isinstance(cls, ast.ClassDef) for node in cls.body)
        source_hashes = {}
        for module in production:
            path = root / "python" / (module.replace(".", "/") + ".py")
            source_hashes[module] = hashlib.sha256(path.read_bytes()).hexdigest()
        record["test_sha256"] = {path.relative_to(root).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest() for path in files}
        record["production_sha256"] = source_hashes
        record["expected_tests"] = expected
        fixture_files = [root / "contracts/fixtures/monitor_sample_versions.json"] if args.stage == "S6" and args.suite == "all" else []
        record["fixture_sha256"] = {path.relative_to(root).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest() for path in fixture_files}
        payload = {"files": {p.name: base64.b64encode(p.read_bytes()).decode("ascii") for p in files},
                   "fixtures": {p.name: base64.b64encode(p.read_bytes()).decode("ascii") for p in fixture_files},
                   "production_sha256": source_hashes, "expected_tests": expected,
                   "pattern": "test_data_operations.py" if args.suite == "operations" else "test_data_*.py"}
        encoded = json.dumps(payload, separators=(",", ":")).encode("utf-8")
        if len(encoded) > 2 * 1024 * 1024:
            raise RuntimeError("Controlled test payload exceeds its limit")
        invocation = [*docker, "run", "--rm", "-i", "--name", name,
                      "--label", "io.finrun.project=finrun", "--label", label,
                      "--network", "none", "--read-only", "--user", "10001:10001",
                      "--cap-drop", "ALL", "--security-opt", "no-new-privileges", "--log-driver", "none",
                      "--memory", "512m", "--memory-swap", "512m", "--pids-limit", "64", "--cpus", "1",
                      "--tmpfs", "/tmp:rw,nosuid,nodev,noexec,size=64m", "--shm-size", "8m",
                      "--entrypoint", "python", image_id, "-c", BOOTSTRAP]
        outcome = execute(invocation, 90, encoded)
        marker = "FINRUN_DATA_CONTAINER_TEST_RESULT="
        summaries = [line[len(marker):] for line in outcome["stdout"].splitlines() if line.startswith(marker)]
        if len(summaries) != 1:
            raise RuntimeError("Expected exactly one bounded test summary")
        summary = json.loads(summaries[0])
        record["execution"] = summary
        if summary.get("result") != "pass" or summary.get("tests_run") != expected or summary.get("uid") != 10001 or summary.get("skipped"):
            raise RuntimeError("Container tests failed, skipped, or did not match their expected count")
        record["exit_confirmed"] = outcome["exit_code"] == 0
        record["result"] = "pass"
    except (RuntimeError, ValueError, KeyError, IndexError) as exc:
        record["error"] = str(exc)
    finally:
        if docker is not None:
            try:
                found = execute([*docker, "ps", "-aq", "--filter", f"label={label}"])["stdout"].split()
                for container_id in found:
                    info = json.loads(execute([*docker, "inspect", container_id])["stdout"])[0]
                    labels = info.get("Config", {}).get("Labels", {})
                    if labels.get("io.finrun.validation.id") != validation_id or labels.get("io.finrun.project") != "finrun" or info.get("Image") != image_id or info.get("Name", "").lstrip("/") != name:
                        raise RuntimeError("Refusing cleanup: container ownership does not match validation")
                    if info.get("State", {}).get("Running"):
                        stopped = execute([*docker, "stop", "--time", "1", container_id], 10, check=False)
                        if stopped["exit_code"]:
                            # A --rm race can make stop return not-found; inspect
                            # only this owned immutable ID before a force kill.
                            still_present = execute([*docker, "ps", "-aq", "--filter", f"label={label}"])["stdout"].split()
                            if container_id in still_present:
                                execute([*docker, "kill", container_id], 10)
                    remaining = execute([*docker, "ps", "-aq", "--filter", f"label={label}"])["stdout"].split()
                    if container_id in remaining:
                        execute([*docker, "rm", container_id], 10)
                remaining = execute([*docker, "ps", "-aq", "--filter", f"label={label}"])["stdout"].split()
                record["remaining_validation_containers"] = remaining
                record["cleanup_complete"] = not remaining
                if remaining:
                    raise RuntimeError("Validation container remains after cleanup")
            except (RuntimeError, ValueError, KeyError, IndexError) as exc:
                record["cleanup_error"] = str(exc)
                record["result"] = "fail"
        if not record.get("cleanup_complete"):
            record["result"] = "fail"
        stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        evidence_prefix = "s6-data-container-tests" if args.stage == "S6" else "data-container-tests"
        evidence = root / f"artifacts/validation/{evidence_prefix}-{args.suite}-{stamp}.json"
        evidence.parent.mkdir(parents=True, exist_ok=True)
        evidence.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps({"validation_id": record["validation_id"], "suite": args.suite, "result": record["result"],
                          "tests_run": record.get("execution", {}).get("tests_run"), "evidence": str(evidence),
                          "cleanup_complete": record["cleanup_complete"], "error": record.get("error")}, ensure_ascii=False, indent=2))
    return 0 if record["result"] == "pass" else 2


if __name__ == "__main__":
    raise SystemExit(main())
