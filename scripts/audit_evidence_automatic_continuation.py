"""Read-only preservation audit for the automatic continuation.

Records hashes from the previous delivered index and frozen production inputs.
Does not inspect service health, execute models or grant release acceptance.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def audit():
    previous_path = ROOT / "docs/evidence/financial-evidence-candidate-delivery-20261028.json"
    previous = json.loads(previous_path.read_text(encoding="utf8"))
    changes, missing = [], []
    for item in previous["files"]:
        path = ROOT / item["path"]
        if not path.is_file():
            missing.append(item["path"])
        elif sha(path) != item["sha256"]:
            changes.append({"path": item["path"], "old_sha256": item["sha256"], "current_sha256": sha(path)})
    # Appended status/validation records are the only permitted modifications
    # to the prior delivery. New implementation is independently versioned.
    allowed = {"docs/STATUS.md", "docs/VALIDATION.md", "docs/evaluation/README.md"}
    unexpected = [item for item in changes if item["path"] not in allowed]
    published_path = ROOT / "docs/evidence/report-reading3-pre-live-review-20261026.json"
    published = json.loads(published_path.read_text(encoding="utf8"))["implementation_sha256"]
    production_changes = [name for name, expected in published.items()
                          if not (ROOT / name).is_file() or sha(ROOT / name) != expected]
    return {
        "status": "pass" if not missing and not unexpected and not production_changes else "failed",
        "previous_index_sha256": sha(previous_path),
        "previous_files_checked": len(previous["files"]),
        "changed_files": changes,
        "missing_files": missing,
        "unexpected_changes": unexpected,
        "published_implementation_files_checked": len(published),
        "published_implementation_changes": production_changes,
        "human_evaluation_required": False,
        "paid_model_calls": 0,
        "production_operations": 0,
        "production_health_checked": False,
        "meaning": "Preservation audit only; no research quality or deployment acceptance."
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    result = audit()
    with args.output.open("x", encoding="utf8") as stream:
        json.dump(result, stream, ensure_ascii=False, indent=2)
    raise SystemExit(0 if result["status"] == "pass" else 1)
