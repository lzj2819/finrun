"""Read-only environment evidence. Never reads credentials or user config."""
from __future__ import annotations

import argparse
import datetime as dt
import json
from pathlib import Path
import platform
import shutil
import subprocess
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")


def decode(data: bytes) -> str:
    if b"\x00" in data:
        return data.decode("utf-16-le", errors="replace").strip()
    return data.decode("utf-8", errors="replace").strip()


def probe(argv: list[str]) -> dict:
    try:
        process = subprocess.run(argv, capture_output=True, timeout=20, check=False)
        return {"command": argv, "exit_code": process.returncode,
                "stdout": decode(process.stdout), "stderr": decode(process.stderr)}
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"command": argv, "exit_code": None, "error": str(exc)}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path)
    options = parser.parse_args()
    root = Path(__file__).resolve().parent.parent
    local_go = root / ".tools/go1.27.2/go/bin/go.exe"
    go_path = str(local_go) if local_go.exists() else shutil.which("go")
    probes = {"python": probe([sys.executable, "--version"])}
    for name, args in {
        "docker_server": ["docker", "version", "--format", "{{json .Server}}"],
        "compose": ["docker", "compose", "version", "--short"],
        "wsl": ["wsl", "--status"],
    }.items():
        executable = shutil.which(args[0])
        probes[name] = probe([executable, *args[1:]]) if executable else {"error": "not installed"}
    probes["go"] = probe([go_path, "version"]) if go_path else {"error": "not found"}
    server = probes["docker_server"]
    try:
        server_data = json.loads(server.get("stdout", ""))
    except json.JSONDecodeError:
        server_data = None
    linux_ready = (server.get("exit_code") == 0 and isinstance(server_data, dict)
                   and server_data.get("Os") == "linux")
    result = {"validation_id": "V-ENV", "stage": "S0",
              "checked_at": dt.datetime.now(dt.timezone.utc).isoformat(),
              "platform": platform.platform(), "probes": probes,
              "linux_engine_ready": linux_ready,
              "result": "pass" if linux_ready and probes["go"].get("exit_code") == 0 else "blocked"}
    rendered = json.dumps(result, ensure_ascii=False, indent=2)
    if options.output:
        options.output.parent.mkdir(parents=True, exist_ok=True)
        options.output.write_text(rendered + "\n", encoding="utf-8")
    print(rendered)
    return 0 if result["result"] == "pass" else 2


if __name__ == "__main__":
    raise SystemExit(main())
