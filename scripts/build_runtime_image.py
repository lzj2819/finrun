"""Cross-compile and package the S3 Runtime using inspected local content only.

The build never reads .env, copies source/configuration into the image, starts a
builder, pulls a registry image, or changes Docker/Go global settings.
"""
from __future__ import annotations

import datetime as dt
import argparse
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import uuid

ROOT = Path(__file__).resolve().parents[1]


def digest(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def build_inputs() -> dict[str, str]:
    candidates = [ROOT / "go.mod", ROOT / "go.sum", ROOT / "contracts/fixtures/tool_metrics_sample.json", ROOT / "contracts/fixtures/monitor_sample_versions.json"]
    candidates.extend((ROOT / "contracts/reference").glob("*.json"))
    candidates.extend((ROOT / "contracts/reference").glob("*.go"))
    for directory in (ROOT / "cmd/runtime", ROOT / "internal"):
        candidates.extend(path for path in directory.rglob("*.go") if not path.name.endswith("_test.go"))
        candidates.extend(directory.rglob("*.sql"))  # schema.sql is compiled via go:embed
        for extension in ("*.html","*.js","*.css","*.woff2","*.txt"):
            candidates.extend(directory.rglob(extension))
    result = {}
    for path in sorted(candidates):
        if path.is_symlink() or not path.resolve().is_relative_to(ROOT.resolve()) or not path.is_file():
            raise RuntimeError("Runtime input is not an ordinary in-workspace file")
        result[path.relative_to(ROOT).as_posix()] = digest(path.read_bytes())
    return result


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser=argparse.ArgumentParser();parser.add_argument('--stage',choices=('S3','S4','S5','S6','S7','HISTORY'),default='S3');args=parser.parse_args()
    record = {"validation_id": "V-"+args.stage+"-RUNTIME-IMAGE", "stage": args.stage, "result": "fail",
              "checked_at": dt.datetime.now(dt.timezone.utc).isoformat(), "steps": [],
              "method": "CGO-disabled Linux Go cross-build; stopped container copy and commit", "cleanup_complete": False}
    docker = ["docker"]
    env = os.environ.copy()
    container_id = None
    build_id = uuid.uuid4().hex
    builder_name = "finrun-runtime-builder-" + build_id
    created = False

    def command(args: list[str], data: bytes | None = None, timeout: int = 40) -> str:
        completed = subprocess.run([*docker, *args], cwd=ROOT, env=env, input=data, capture_output=True, timeout=timeout)
        step = {"args": args, "exit_code": completed.returncode,
                "stdout": completed.stdout.decode("utf-8", "replace").strip(),
                "stderr": completed.stderr.decode("utf-8", "replace").strip()}
        record["steps"].append(step)
        if completed.returncode:
            raise RuntimeError("Local Docker operation failed; inspect build evidence")
        return step["stdout"]

    try:
        source_hashes = build_inputs()
        record["source_sha256"] = source_hashes
        go_binary = ROOT / (".tools/go1.27.2/go/bin/go.exe" if os.name == "nt" else ".tools/go1.27.2/go/bin/go")
        if not go_binary.is_file():
            raise RuntimeError("Verified local Go toolchain is missing; run bootstrap-go first")
        output = ROOT / ".cache/runtime-linux"
        output.parent.mkdir(parents=True, exist_ok=True)
        if output.is_symlink() or not output.resolve().is_relative_to(ROOT.resolve()):
            raise RuntimeError("Runtime output path must remain an ordinary workspace file")
        go_env = env.copy()
        go_env.update({"CGO_ENABLED": "0", "GOOS": "linux", "GOARCH": "amd64", "GOTOOLCHAIN": "local",
                       "GOPROXY": "off", "GOFLAGS": "", "GOCACHE": str(ROOT / ".cache/go-build"),
                       "GOMODCACHE": env.get("GOMODCACHE", str(ROOT / ".cache/go-mod"))})
        compiled = subprocess.run([str(go_binary), "build", "-trimpath", "-buildvcs=false", "-ldflags=-buildid=",
                                   "-o", str(output), "./cmd/runtime"], cwd=ROOT, env=go_env, capture_output=True, timeout=180)
        record["compile"] = {"exit_code": compiled.returncode, "GOOS": "linux", "GOARCH": "amd64", "CGO_ENABLED": "0",
                             "GOPROXY": "off", "stdout": compiled.stdout.decode("utf-8", "replace"),
                             "stderr": compiled.stderr.decode("utf-8", "replace")}
        if compiled.returncode:
            raise RuntimeError("Runtime Linux compilation failed; inspect build evidence")
        if build_inputs() != source_hashes:
            raise RuntimeError("Runtime inputs changed during compilation; rerun on stable source")
        binary = output.read_bytes()
        if not binary.startswith(b"\x7fELF"):
            raise RuntimeError("Cross-compiled Runtime is not an ELF binary")
        record["binary_sha256"] = digest(binary)
        endpoint = command(["context", "inspect", "--format", "{{.Endpoints.docker.Host}}"])
        if not (endpoint.startswith("npipe:////./pipe/") or endpoint == "unix:///var/run/docker.sock"):
            raise RuntimeError("Only the configured local Docker Engine may be used")
        docker = ["docker", "--host", endpoint]
        env.pop("DOCKER_HOST", None)
        env.pop("DOCKER_CONTEXT", None)
        base = json.loads((ROOT / "deploy/base-image.json").read_text(encoding="utf-8"))
        base_id = base["local_image_id"]
        base_info = json.loads(command(["image", "inspect", base_id]))[0]
        if base_info["Id"] != base_id or base_info["Os"] != "linux" or base_info["Architecture"] != "amd64":
            raise RuntimeError("Runtime fixed Python base content or platform differs")
        postgres = json.loads(command(["image", "inspect", "postgres:16-alpine"]))[0]
        if postgres["Os"] != "linux" or postgres["Architecture"] != "amd64":
            raise RuntimeError("Local PostgreSQL image must be Linux amd64")
        record["base_image_id"] = base_id
        record["postgres_image"] = {"id": postgres["Id"], "repo_digests": postgres.get("RepoDigests", []),
                                     "selection": "inspected local postgres:16-alpine; deploy using this immutable ID"}
        # Narrow Dockerfile context: no repository .env, Go source or dependency
        # cache can be copied, even if a caller invokes Docker build manually.
        context_dir = ROOT / ".cache/runtime-image-context"
        context_dir.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(output, context_dir / "runtime")
        fixture = (ROOT / "contracts/fixtures/tool_metrics_sample.json").read_bytes()
        (context_dir / "tool_metrics_sample.json").write_bytes(fixture)
        monitor_fixture = (ROOT / "contracts/fixtures/monitor_sample_versions.json").read_bytes()
        (context_dir / "monitor_sample_versions.json").write_bytes(monitor_fixture)
        shutil.copyfile(ROOT / "deploy/Dockerfile.runtime", context_dir / "Dockerfile")
        record["copied_files"] = {"runtime": digest(binary), "tool_metrics_sample.json": digest(fixture), "monitor_sample_versions.json":digest(monitor_fixture)}
        created = True  # reconcile the unique name even if create's response is lost
        container_id = command(["container", "create", "--name", builder_name, "--pull", "never",
                                "--label", "io.finrun.project=finrun", "--label", "io.finrun.component=image-builder",
                                "--label", "io.finrun.build_id=" + build_id, "--network", "none", "--cap-drop", "ALL",
                                "--security-opt", "no-new-privileges=true", "--memory", "128m", "--pids-limit", "16", base_id])
        buffer = io.BytesIO()
        with tarfile.open(fileobj=buffer, mode="w") as archive:
            for name in ("opt", "opt/finrun", "opt/finrun/contracts", "opt/finrun/contracts/fixtures", "var", "var/lib", "var/lib/finrun", "var/lib/finrun/artifacts"):
                info = tarfile.TarInfo(name)
                info.type, info.mode, info.mtime = tarfile.DIRTYPE, 0o755, 0
                archive.addfile(info)
            for name, raw, mode in (("opt/finrun/runtime", binary, 0o755),
                                     ("opt/finrun/contracts/fixtures/tool_metrics_sample.json", fixture, 0o644), ("opt/finrun/contracts/fixtures/monitor_sample_versions.json", (ROOT / "contracts/fixtures/monitor_sample_versions.json").read_bytes(), 0o644)):
                info = tarfile.TarInfo(name)
                info.size, info.mode, info.mtime = len(raw), mode, 0
                archive.addfile(info, io.BytesIO(raw))
        command(["cp", "-", container_id + ":/"], buffer.getvalue())
        commit = ["container", "commit"]
        for change in ("USER 0:0", "WORKDIR /opt/finrun", "ENV HOME=/tmp", "ENTRYPOINT [\"/opt/finrun/runtime\"]", "CMD []"):
            commit.extend(["--change", change])
        tag = "finrun-runtime:"+args.stage.lower()
        if args.stage == 'HISTORY':
            tag += '-' + build_id[:12]
        image_id = command([*commit, container_id, tag], timeout=180)
        image = json.loads(command(["image", "inspect", image_id]))[0]
        if image["Id"] != image_id or image["Config"]["User"] != "0:0" or image["Config"]["Entrypoint"] != ["/opt/finrun/runtime"]:
            raise RuntimeError("Committed Runtime image configuration differs")
        if build_inputs() != source_hashes:
            raise RuntimeError("Runtime inputs changed while packaging; image cannot be accepted as current")
        record["image_id"] = image_id
        record["result"] = "pass"
    except (OSError, ValueError, RuntimeError, KeyError, subprocess.SubprocessError) as exc:
        record["error"] = str(exc)
    finally:
        # Reconcile a possibly lost create response using the unique name. Only
        # this build's labelled, never-started container is eligible for removal.
        if created or container_id:
            try:
                found = json.loads(command(["container", "inspect", container_id or builder_name]))[0]
                labels = found["Config"].get("Labels") or {}
                if labels.get("io.finrun.project") != "finrun" or labels.get("io.finrun.build_id") != build_id or found["State"]["Running"] or found["State"]["Status"] != "created":
                    raise RuntimeError("Builder ownership/never-started state not confirmed; not removed")
                command(["container", "rm", found["Id"]])
                if command(["container", "ls", "-a", "-q", "--filter", "label=io.finrun.build_id=" + build_id]):
                    raise RuntimeError("Builder cleanup not confirmed")
                record["cleanup_complete"] = True
            except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
                record["result"] = "fail"
                record["cleanup_error"] = str(exc)
        else:
            record["cleanup_complete"] = True
        stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        path = ROOT / "artifacts/validation" / (args.stage.lower()+"-runtime-image-" + stamp + ".json")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps({"result": record["result"], "evidence": str(path), "image_id": record.get("image_id"),
                          "postgres_image_id": record.get("postgres_image", {}).get("id"), "error": record.get("error"),
                          "cleanup_complete": record["cleanup_complete"]}, ensure_ascii=False))
    return 0 if record["result"] == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())
