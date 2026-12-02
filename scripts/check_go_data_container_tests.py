"""Run the three S2 Go test binaries on Linux with isolated local Docker.

Cross-compilation uses only the verified workspace Go toolchain/module cache.
Only trusted binaries and checked contract fixtures are sent via stdin. No host
bind mounts, external data, registry access, model keys or service tokens enter
the container. The base is the fixed local Python 3.12 content-addressed image.
"""
from __future__ import annotations

import base64
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import uuid

ROOT = Path(__file__).resolve().parents[1]
PACKAGES = ("snapshot", "artifacts", "dataapi")
MAX_PAYLOAD = 64 * 1024 * 1024
RUNNER = r'''
import base64,hashlib,json,os,pathlib,platform,re,subprocess,sys
root=pathlib.Path('/tmp/finrun')
result={'platform':platform.system(),'architecture':platform.machine(),'python':platform.python_version(),
        'uid':os.getuid(),'cases':[],'result':'fail'}
try:
    if result['platform']!='Linux' or result['architecture']!='x86_64' or result['uid']!=10001:
        raise RuntimeError('Runner platform/nonroot identity differs')
    request=json.loads(sys.stdin.buffer.read(64*1024*1024+1))
    if request['schema_version']!='s2-linux-go-tests.v1' or set(request['packages'])!={'snapshot','artifacts','dataapi'}:
        raise RuntimeError('Unexpected fixed test set')
    for entry in request['files']:
        path=pathlib.PurePosixPath(entry['path'])
        if path.is_absolute() or '..' in path.parts or len(path.parts)<2:
            raise RuntimeError('Untrusted injection path')
        expected_binary=path.as_posix() in {'internal/'+p+'/'+p+'.test' for p in request['packages']}
        expected_fixture=path.parts[:2]==('contracts','fixtures') and path.suffix=='.json' and len(path.parts)==3
        if not(expected_binary or expected_fixture):
            raise RuntimeError('Unexpected injection content')
        raw=base64.b64decode(entry['body_base64'],validate=True)
        if hashlib.sha256(raw).hexdigest()!=entry['sha256'] or len(raw)!=entry['size_bytes']:
            raise RuntimeError('Injection content hash/size mismatch')
        destination=root.joinpath(*path.parts)
        destination.parent.mkdir(parents=True,exist_ok=True)
        with destination.open('xb') as handle:
            handle.write(raw)
        destination.chmod(0o500 if expected_binary else 0o400)
    del request['files']
    for package in ('snapshot','artifacts','dataapi'):
        cwd=root/'internal'/package
        expected=request['packages'][package]
        process=subprocess.run([str(cwd/(package+'.test')),'-test.v','-test.timeout=45s'],
                               cwd=cwd,capture_output=True,text=True,timeout=52)
        output=process.stdout
        passed=re.findall(r'^--- PASS: (Test\w+) ',output,re.M)
        skipped=re.findall(r'^\s*--- SKIP: (\S+)',output,re.M)
        started=re.findall(r'^=== RUN\s+(Test\w+)\s*$',output,re.M)
        case={'package':'internal/'+package,'exit_code':process.returncode,'stdout':output,'stderr':process.stderr,
              'expected_tests':expected,'started_tests':started,'passed_tests':passed,'skipped_tests':skipped,
              'result':'pass' if process.returncode==0 and sorted(started)==sorted(expected)
                         and sorted(passed)==sorted(expected) and not skipped else 'fail'}
        result['cases'].append(case)
    if all(case['result']=='pass' for case in result['cases']) and len(result['cases'])==3:
        result['result']='pass'
except Exception as error:
    result['error']=type(error).__name__+': '+str(error)
print(json.dumps(result,ensure_ascii=False,separators=(',',':')),flush=True)
sys.exit(0 if result['result']=='pass' else 1)
'''


def digest(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def sources() -> dict[str, str]:
    paths = [ROOT / "go.mod", ROOT / "go.sum", ROOT / "deploy/base-image.json", Path(__file__)]
    for package in PACKAGES:
        paths.extend((ROOT / "internal" / package).glob("*.go"))
    paths.extend((ROOT / "contracts/fixtures").glob("*.json"))
    return {path.relative_to(ROOT).as_posix(): digest(path.read_bytes()) for path in sorted(set(paths))}


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    unique = uuid.uuid4().hex
    record = {"validation_id": "V-S2-GO-LINUX", "stage": "S2", "result": "fail",
              "checked_at": dt.datetime.now(dt.timezone.utc).isoformat(),
              "scope": "Trusted cross-compiled S2 Go tests on actual Linux, including os.Link no-overwrite artifact publication; no external network.",
              "steps": [], "source_sha256": sources(), "cases": [], "cleanup_complete": False}
    env = os.environ.copy()
    for key in list(env):
        if key.startswith("FINRUN_DOCKER_") or key in {"DOCKER_HOST", "DOCKER_CONTEXT"}:
            env.pop(key, None)
    env.update({"GOTOOLCHAIN": "local", "GOCACHE": str(ROOT / ".cache/go-build"),
                "GOMODCACHE": str(ROOT / ".cache/go-mod"), "GOPROXY": "off", "CGO_ENABLED": "0",
                "GOOS": "linux", "GOARCH": "amd64"})
    label = "io.finrun.validation=s2-go-linux-" + unique
    name = "finrun-s2-go-linux-" + unique[:16]
    docker, image_id, created, container_id = [], None, False, None

    def execute(argv: list[str], *, timeout: int = 20, stdin: bytes | None = None, allow_failure: bool = False) -> dict:
        # Inputs contain no credentials. Binary payload bytes are not logged.
        shown = ["<fixed-python-runner>" if arg == RUNNER else arg for arg in argv]
        step = {"command": shown}
        try:
            process = subprocess.run(argv, cwd=ROOT, env=env, input=stdin, capture_output=True, timeout=timeout)
            step.update(exit_code=process.returncode, stdout=process.stdout.decode("utf-8", "replace"),
                        stderr=process.stderr.decode("utf-8", "replace"))
        except subprocess.TimeoutExpired as error:
            step.update(timed_out=True, stdout=(error.stdout or b"").decode("utf-8", "replace"),
                        stderr=(error.stderr or b"").decode("utf-8", "replace"))
            record["steps"].append(step)
            raise RuntimeError("Bounded command timed out; inspect preserved output and cleanup") from error
        record["steps"].append(step)
        if process.returncode and not allow_failure:
            raise RuntimeError("Command failed; see preserved step evidence")
        return step

    def inspect_container() -> dict | None:
        found = execute([*docker, "inspect", name], allow_failure=True)
        if found["exit_code"]:
            return None
        inspection = json.loads(found["stdout"])[0]
        labels = inspection["Config"].get("Labels") or {}
        if labels.get("io.finrun.validation") != label.split("=", 1)[1] or inspection["Image"] != image_id:
            raise RuntimeError("Container ownership/image changed; will not mutate it")
        return inspection

    try:
        go = ROOT / ".tools/go1.27.2/go/bin/go.exe"
        record["go_version"] = execute([str(go), "version"])["stdout"].strip()
        folder = ROOT / ".cache/s2-linux-test"
        folder.mkdir(parents=True, exist_ok=True)
        payload = {"schema_version": "s2-linux-go-tests.v1", "packages": {}, "files": []}
        binaries = {}
        for package in PACKAGES:
            binary = folder / (package + ".test")
            execute([str(go), "test", "-c", "-o", str(binary), "./internal/" + package], timeout=120)
            body = binary.read_bytes()
            if not body.startswith(b"\x7fELF\x02\x01"):
                raise RuntimeError("Cross compilation did not produce a 64-bit little-endian ELF")
            relative = f"internal/{package}/{package}.test"
            payload["files"].append({"path": relative, "body_base64": base64.b64encode(body).decode("ascii"),
                                     "sha256": digest(body), "size_bytes": len(body)})
            binaries[package] = {"sha256": digest(body), "size_bytes": len(body), "format": "ELF64/Linux/amd64"}
            test_names = []
            for path in (ROOT / "internal" / package).glob("*_test.go"):
                test_names.extend(re.findall(r"^func\s+(Test\w+)\s*\(\s*\w+\s+\*testing\.T\b", path.read_text(encoding="utf-8"), re.M))
            if not test_names or len(test_names) != len(set(test_names)):
                raise RuntimeError("Could not identify a unique nonempty trusted test set")
            payload["packages"][package] = sorted(test_names)
        for fixture in sorted((ROOT / "contracts/fixtures").glob("*.json")):
            if fixture.is_symlink():
                raise RuntimeError("Contract fixture must not be a symlink")
            body = fixture.read_bytes()
            payload["files"].append({"path": fixture.relative_to(ROOT).as_posix(), "body_base64": base64.b64encode(body).decode("ascii"),
                                     "sha256": digest(body), "size_bytes": len(body)})
        if sources() != record["source_sha256"]:
            raise RuntimeError("Source files changed during compilation; rerun after edits finish")
        data = json.dumps(payload, separators=(",", ":")).encode("utf-8")
        if len(data) > MAX_PAYLOAD:
            raise RuntimeError("Trusted binary injection exceeds 64 MiB")
        record.update(binaries=binaries, injection_bytes=len(data), injection_sha256=digest(data), runner_sha256=digest(RUNNER.encode()))
        endpoint = execute(["docker", "context", "inspect", "--format", "{{.Endpoints.docker.Host}}"])["stdout"].strip()
        if not (endpoint.startswith("npipe:////./pipe/") or endpoint == "unix:///var/run/docker.sock"):
            raise RuntimeError("Only the configured local Engine is permitted")
        docker = ["docker", "--host", endpoint]
        record["endpoint"] = endpoint
        server = json.loads(execute([*docker, "version", "--format", "{{json .Server}}"])["stdout"])
        if server.get("Os") != "linux" or server.get("Arch") != "amd64":
            raise RuntimeError("A Linux amd64 Docker Engine is required")
        record["engine"] = {key: server.get(key) for key in ("Version", "ApiVersion", "Os", "Arch", "KernelVersion")}
        base = json.loads((ROOT / "deploy/base-image.json").read_text(encoding="utf-8"))
        image_id = base["local_image_id"]
        inspected_image = json.loads(execute([*docker, "image", "inspect", image_id])["stdout"])[0]
        if inspected_image["Id"] != image_id or inspected_image["Os"] != "linux" or inspected_image["Architecture"] != "amd64":
            raise RuntimeError("Fixed local Python base does not match recorded platform/content ID")
        record["image_id"] = image_id
        # The container name is known before create so cleanup can recover from
        # a lost create reply. Ownership labels are checked before stop/remove.
        created = True
        created_step = execute([*docker, "create", "--name", name, "--label", "io.finrun.project=finrun", "--label", label,
                               "--label", "io.finrun.role=s2-go-linux-tests", "--network=none", "--user=10001:10001",
                               "--read-only", "--cap-drop=ALL", "--security-opt=no-new-privileges", "--memory=256m",
                               "--memory-swap=256m", "--pids-limit=64", "--cpus=1", "--log-driver=none",
                               "--tmpfs", "/tmp:rw,size=128m,uid=10001,gid=10001,mode=1777,exec", "-i", "--entrypoint=python",
                               image_id, "-c", RUNNER])
        container_id = created_step["stdout"].strip()
        record["container_id"], record["validation_label"] = container_id, label
        inspection = inspect_container()
        host = inspection["HostConfig"]
        if (inspection["Config"]["User"] != "10001:10001" or host["NetworkMode"] != "none"
                or not host["ReadonlyRootfs"] or host["Memory"] != 256 * 1024 * 1024
                or host["MemorySwap"] != 256 * 1024 * 1024 or host["PidsLimit"] != 64
                or host["NanoCpus"] != 1_000_000_000 or host.get("Binds") or host.get("Mounts")
                or "ALL" not in host["CapDrop"] or "no-new-privileges" not in host["SecurityOpt"]):
            raise RuntimeError("Actual test-container configuration differs from intended limits")
        record["container_policy"] = {"network": host["NetworkMode"], "user": inspection["Config"]["User"],
                                      "readonly_rootfs": host["ReadonlyRootfs"], "memory": host["Memory"],
                                      "memory_swap": host["MemorySwap"], "pids_limit": host["PidsLimit"],
                                      "nano_cpus": host["NanoCpus"], "cap_drop": host["CapDrop"], "security_opt": host["SecurityOpt"],
                                      "tmpfs": host["Tmpfs"], "bind_mounts": host.get("Binds"), "cgroup_namespace": host.get("CgroupnsMode")}
        execution = execute([*docker, "start", "--attach", "--interactive", name], timeout=170, stdin=data, allow_failure=True)
        result = json.loads(execution["stdout"])
        record["cases"], record["runner"] = result["cases"], {key: value for key, value in result.items() if key != "cases"}
        inspection = inspect_container()
        state = inspection["State"]
        record["exit_confirmed"] = not state["Running"] and state["Status"] == "exited"
        record["exit_code"], record["oom_killed"] = state["ExitCode"], state["OOMKilled"]
        if (execution["exit_code"] != 0 or result["result"] != "pass" or len(record["cases"]) != 3
                or not record["exit_confirmed"] or record["exit_code"] != 0 or record["oom_killed"]):
            raise RuntimeError("Not all actual Linux tests completed and passed")
        if sources() != record["source_sha256"]:
            raise RuntimeError("Source files changed during test execution; cannot attribute this evidence to current code")
        record["result"] = "pass"
    except (OSError, ValueError, KeyError, TypeError, RuntimeError, subprocess.SubprocessError) as error:
        record["error"] = type(error).__name__ + ": " + str(error)
    finally:
        if created and docker:
            try:
                inspection = inspect_container()
                if inspection is not None:
                    if inspection["State"]["Running"]:
                        stopped = execute([*docker, "stop", "--time=2", name], timeout=12, allow_failure=True)
                        inspection = inspect_container()
                        if inspection and inspection["State"]["Running"]:
                            execute([*docker, "kill", name], timeout=10)
                            inspection = inspect_container()
                    if inspection is None or inspection["State"]["Running"]:
                        raise RuntimeError("Container exit cannot be confirmed; removal not inferred")
                    record["cleanup_exit_confirmed"] = True
                    execute([*docker, "rm", name], timeout=15)
                residue = execute([*docker, "ps", "--all", "--quiet", "--filter", "label=" + label])["stdout"].strip()
                record["residual_containers"] = residue.splitlines() if residue else []
                record["cleanup_complete"] = not record["residual_containers"] and inspect_container() is None
                if not record["cleanup_complete"]:
                    raise RuntimeError("Project validation label still has residual containers")
            except (OSError, ValueError, KeyError, RuntimeError, subprocess.SubprocessError) as error:
                record["cleanup_error"] = str(error)
                record["cleanup_complete"] = False
        if record["result"] == "pass" and not record["cleanup_complete"]:
            record["result"] = "fail"
        stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        path = ROOT / "artifacts/validation" / f"s2-go-linux-tests-{stamp}-{unique[:8]}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps({"result": record["result"], "cases": [{"package": case["package"], "result": case["result"],
                                                                 "passed_count": len(case["passed_tests"])} for case in record["cases"]],
                          "exit_confirmed": record.get("exit_confirmed"), "cleanup_complete": record["cleanup_complete"],
                          "evidence": str(path), "error": record.get("error"), "cleanup_error": record.get("cleanup_error")}, ensure_ascii=False))
    return 0 if record["result"] == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())
