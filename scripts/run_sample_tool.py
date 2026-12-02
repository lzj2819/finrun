"""Run the explicit S1 synthetic example; no sources, model or Docker required."""
from __future__ import annotations
import datetime as dt
import json
import os
from pathlib import Path
import subprocess
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

root = Path(__file__).resolve().parent.parent
raw = (root / "contracts/fixtures/tool_metrics_sample.json").read_bytes()
request = json.loads(raw)
if request["snapshot"]["source_mode"] != "sample":
    raise SystemExit("The demo requires an explicitly labelled sample snapshot.")
env = os.environ.copy()
env["PYTHONPATH"] = str(root / "python")
env["PYTHONIOENCODING"] = "utf-8"
completed = subprocess.run([sys.executable, "-m", "finrun_tools", "financial_metrics"],
                           input=raw.rstrip(b"\r\n") + b"\n", cwd=root, env=env,
                           capture_output=True, timeout=5)
response = json.loads(completed.stdout)
timestamp = dt.datetime.now(dt.timezone.utc)
evidence = root / f"artifacts/validation/sample-tool-{timestamp:%Y%m%dT%H%M%SZ}.json"
evidence.parent.mkdir(parents=True, exist_ok=True)
record = {"validation_id": "V-SAMPLE-TOOL", "stage": "S1",
          "checked_at": timestamp.isoformat(), "source_mode": "sample",
          "scope": "synthetic fixed-tool output; not online data, model analysis or a formal research report",
          "exit_code": completed.returncode, "response": response,
          "stderr": completed.stderr.decode("utf-8", errors="replace")}
evidence.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
print(json.dumps({"source_mode": "sample", "status": response.get("status"), "evidence": str(evidence),
                  "metrics": {key: metric["value_decimal"] for key, metric in response.get("result", {}).get("metrics", {}).items()}}, ensure_ascii=False, indent=2))
raise SystemExit(completed.returncode)
