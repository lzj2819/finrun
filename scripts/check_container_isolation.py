"""Opt-in real, bounded S1 isolation cases using an already built local probe image."""
from __future__ import annotations
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parent.parent


def main() -> int:
    record = {"validation_id": "V-CONTAINER-ISOLATION", "stage": "S1",
              "checked_at": dt.datetime.now(dt.timezone.utc).isoformat(), "result": "fail", "steps": [], "cases": []}
    env = os.environ.copy()
    env.update({"GOTOOLCHAIN": "local", "GOCACHE": str(ROOT / ".cache/go-build"),
                "GOMODCACHE": str(ROOT / ".cache/go-mod"), "GOPROXY": "off"})

    def execute(argv: list[str], timeout: int = 20, allow_failure: bool = False) -> dict:
        result = subprocess.run(argv, cwd=ROOT, env=env, capture_output=True, timeout=timeout)
        step = {"command": argv, "exit_code": result.returncode,
                "stdout": result.stdout.decode("utf-8", errors="replace"),
                "stderr": result.stderr.decode("utf-8", errors="replace")}
        record["steps"].append(step)
        if result.returncode and not allow_failure:
            raise RuntimeError("Preparation failed; see step evidence")
        return step

    try:
        endpoint = execute(["docker", "context", "inspect", "--format", "{{.Endpoints.docker.Host}}"])["stdout"].strip()
        if not (endpoint.startswith("npipe:////./pipe/") or endpoint == "unix:///var/run/docker.sock"):
            raise RuntimeError("Only a checked local Docker endpoint is permitted")
        env.pop("DOCKER_HOST", None)
        env.pop("DOCKER_CONTEXT", None)
        image = execute(["docker", "--host", endpoint, "image", "inspect", "finrun-probe:s1", "--format", "{{.Id}}"])["stdout"].strip()
        env["FINRUN_DOCKER_TEST_IMAGE"], env["FINRUN_DOCKER_HOST"] = image, endpoint
        record["image"], record["endpoint"] = image, endpoint
        executable = ROOT / ".cache/finrun-sandbox.test.exe"
        execute([str(ROOT / ".tools/go1.27.2/go/bin/go.exe"), "test", "-c", "-o", str(executable), "./internal/sandbox"], 120)
        record["test_binary_sha256"] = hashlib.sha256(executable.read_bytes()).hexdigest()
        # The test's cwd is the package directory, matching go test's fixture lookup.
        result = subprocess.run([str(executable), "-test.run", "^TestDockerResourceProbes$", "-test.v"],
                                cwd=ROOT / "internal/sandbox", env=env, capture_output=True, timeout=120)
        stdout = result.stdout.decode("utf-8", errors="replace")
        record["steps"].append({"command": [str(executable), "-test.run", "^TestDockerResourceProbes$", "-test.v"],
                                "exit_code": result.returncode, "stdout": stdout,
                                "stderr": result.stderr.decode("utf-8", errors="replace")})
        for line in stdout.splitlines():
            if "FINRUN_DOCKER_CASE " in line:
                record["cases"].append(json.loads(line.split("FINRUN_DOCKER_CASE ", 1)[1]))
        names = [case["case"] for case in record["cases"]]
        expected = ["policy", "timeout", "output_limit", "memory_limit", "tmp_limit", "cpu_limit", "pids_limit"]
        if result.returncode == 0 and names == expected and all(c["result"] == "pass" for c in record["cases"]):
            record["result"] = "pass"
        else:
            record["error"] = "Not all expected cases were executed and passed; inspect assertions and cleanup evidence."
    except (OSError, ValueError, KeyError, RuntimeError, subprocess.TimeoutExpired) as exc:
        record["error"] = str(exc)
    finally:
        timestamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        path = ROOT / f"artifacts/validation/container-isolation-{timestamp}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps({"result": record["result"], "evidence": str(path), "cases": [{"case": c["case"], "result": c["result"]} for c in record["cases"]], "error": record.get("error")}, ensure_ascii=False, indent=2))
    return 0 if record["result"] == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())
