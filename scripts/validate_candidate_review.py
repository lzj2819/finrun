"""Validate a returned form's binding/format; does not authenticate reviewers."""
import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "python"))
from finrun_data.candidate_annotations import validate_review_form


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("form", type=Path)
    parser.add_argument("candidates", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    form = json.loads(args.form.read_text(encoding="utf8"))
    corpus = (ROOT / "docs/evaluation/financial-evidence-20261028/document-corpus.v1.json").read_bytes()
    schema = (ROOT / "contracts/schemas/evidence-candidate-annotations.experimental.schema.json").read_bytes()
    errors = validate_review_form(form, args.candidates.read_bytes(), corpus, schema)
    result = {"status": "format_valid_only" if not errors else "invalid_or_pending", "errors": errors,
              "human_authentication": "not_performed", "gold_status": "not_approved"}
    with args.output.open("x", encoding="utf8") as file:
        json.dump(result, file, ensure_ascii=False, indent=2)
    return 0 if not errors else 1


if __name__ == "__main__": raise SystemExit(main())
