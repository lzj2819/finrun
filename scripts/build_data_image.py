"""Build a staged data image from fixed local wheels without build-time networking."""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import uuid
import zipfile
from email.parser import BytesParser

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser()
    parser.add_argument("--stage", choices=("S2", "S6"), default="S2")
    args = parser.parse_args()
    prefix = args.stage.lower()
    image_reference = "finrun-data:" + prefix
    record = {"validation_id": f"V-{args.stage}-DATA-IMAGE", "stage": args.stage, "result": "fail",
              "image_reference": image_reference,
              "checked_at": dt.datetime.now(dt.timezone.utc).isoformat(), "wheels": [], "source_sha256": {}}
    context = ROOT / ".cache" / (prefix + "-build-" + uuid.uuid4().hex)
    context.mkdir(parents=True)
    try:
        required = {}
        for line in (ROOT / "deploy/requirements-data.txt").read_text().splitlines():
            if line and not line.startswith("#"):
                name, version = line.split("==")
                required[name.replace("_", "-").lower()] = version
        lock, seen = [], set()
        (context / "wheels").mkdir()
        for wheel in sorted((ROOT / ".cache/s2-wheels").glob("*.whl")):
            with zipfile.ZipFile(wheel) as archive:
                metadata_names = [n for n in archive.namelist() if n.endswith(".dist-info/METADATA")]
                if len(metadata_names) != 1:
                    raise RuntimeError("Wheel metadata identity is ambiguous")
                metadata = BytesParser().parsebytes(archive.read(metadata_names[0]))
            name, version = metadata["Name"].replace("_", "-").lower(), metadata["Version"]
            if name not in required or required[name] != version or name in seen:
                raise RuntimeError("Wheel cache differs from the exact dependency list")
            seen.add(name)
            digest = hashlib.sha256(wheel.read_bytes()).hexdigest()
            record["wheels"].append({"name": name, "version": version, "filename": wheel.name, "sha256": digest})
            lock.append(f"{name}=={version} --hash=sha256:{digest}")
            shutil.copyfile(wheel, context / "wheels" / wheel.name)
        if seen != set(required):
            raise RuntimeError("Download the complete fixed Python 3.12 Linux wheel set first")
        lock_text = "# CPython 3.12 / Linux amd64; generated from inspected PyPI wheel archives.\n" + "\n".join(sorted(lock)) + "\n"
        # All inputs remain in this workspace. No credential/config file copied.
        (ROOT / "deploy/requirements-data.lock").write_text(lock_text, encoding="utf-8")
        (context / "requirements-data.lock").write_text(lock_text, encoding="utf-8")
        for package in ("finrun_data", "finrun_tools"):
            destination = context / "python" / package
            destination.mkdir(parents=True)
            for path in sorted((ROOT / "python" / package).glob("*.py")):
                if path.is_symlink():
                    raise RuntimeError("Source symlinks are not build inputs")
                shutil.copyfile(path, destination / path.name)
                record["source_sha256"][f"python/{package}/{path.name}"] = hashlib.sha256(path.read_bytes()).hexdigest()
        (context/"LICENSES").mkdir()
        for relative in ("THIRD_PARTY_NOTICES.md","LICENSES/AKShare-MIT.txt"):
            shutil.copyfile(ROOT/relative,context/relative)
            record["source_sha256"][relative]=hashlib.sha256((ROOT/relative).read_bytes()).hexdigest()
        base = json.loads((ROOT / "deploy/base-image.json").read_text())
        endpoint = subprocess.run(["docker", "context", "inspect", "--format", "{{.Endpoints.docker.Host}}"],
                                  capture_output=True, check=True, timeout=15).stdout.decode().strip()
        if not (endpoint.startswith("npipe:////./pipe/") or endpoint == "unix:///var/run/docker.sock"):
            raise RuntimeError("Only the configured local Engine is supported")
        docker = ["docker", "--host", endpoint]
        inspected = json.loads(subprocess.run([*docker, "image", "inspect", base["local_image_id"]],
                                             capture_output=True, check=True, timeout=15).stdout)[0]
        if inspected["Id"] != base["local_image_id"] or inspected["Os"] != "linux" or inspected["Architecture"] != "amd64":
            raise RuntimeError("Selected fixed local base does not match")
        dockerfile = f'''FROM python:3.12-slim@{base["local_image_id"]}
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/opt/finrun/python HOME=/tmp
WORKDIR /opt/finrun
COPY wheels/ /wheels/
COPY requirements-data.lock /opt/finrun/requirements-data.lock
RUN python -m pip install --no-index --find-links=/wheels --require-hashes --no-cache-dir -r requirements-data.lock
COPY python/ /opt/finrun/python/
COPY THIRD_PARTY_NOTICES.md /opt/finrun/THIRD_PARTY_NOTICES.md
COPY LICENSES/ /opt/finrun/LICENSES/
USER 10001:10001
ENTRYPOINT ["python","-m","finrun_data"]
'''
        (context / "Dockerfile").write_text(dockerfile, encoding="utf-8")
        result = subprocess.run([*docker, "build", "--network=none", "--pull=false", "--provenance=false", "--sbom=false",
                                 "-t", image_reference, str(context)], capture_output=True, timeout=150)
        record["build_stdout"] = result.stdout.decode("utf-8", "replace")
        record["build_stderr"] = result.stderr.decode("utf-8", "replace")
        record["build_exit_code"] = result.returncode
        if result.returncode:
            raise RuntimeError("Offline data image build failed; see recorded build output")
        record["image_id"] = subprocess.run([*docker, "image", "inspect", image_reference, "--format", "{{.Id}}"],
                                             capture_output=True, check=True, timeout=15).stdout.decode().strip()
        record["result"] = "pass"
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
        record["error"] = str(exc)
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    path = ROOT / "artifacts/validation" / f"{prefix}-data-image-{stamp}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"result": record["result"], "evidence": str(path), "image_id": record.get("image_id"),
                      "error": record.get("error")}, ensure_ascii=False))
    return 0 if record["result"] == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())
