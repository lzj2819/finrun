"""Validate availability of paired human-reviewed evaluation inputs, without models."""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "python"))
from finrun_data.candidate_annotations import assert_gold_eligible


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("questions", type=Path)
    parser.add_argument("results", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    questions = json.loads(args.questions.read_text(encoding="utf-8"))["items"]
    results = json.loads(args.results.read_text(encoding="utf-8"))["items"]
    pending = [q.get("id", q.get("question_id", "unknown")) for q in questions if q.get("annotation_status") != "complete" or q.get("review_status") != "complete"]
    known = {q.get("id", q.get("question_id")) for q in questions}
    invalid = [r.get("question_id") for r in results if r.get("question_id") not in known]
    output = {"status": "not_evaluated", "question_count": len(questions), "pending_annotation_count": len(pending),
              "pending_question_ids": pending, "result_count": len(results), "invalid_question_ids": invalid,
              "reason": "No complete reviewed reference and paired results; no quality metrics calculated."}
    try:
        assert_gold_eligible(questions)
        gold_eligible = True
    except ValueError:
        gold_eligible = False
    if not pending and not invalid and questions and results and gold_eligible:
        pairs = {(r.get("question_id"), r.get("scheme")): r for r in results}
        pairing_fields = ("document_set_hash", "fact_snapshot_hash", "model_version", "output_contract", "send_limit", "token_limit")
        eligible = len(pairs) == len(results)
        for q in questions:
            qid = q.get("id", q.get("question_id"))
            alternatives = q.get("required_evidence_sets")
            if not isinstance(alternatives, list) or not alternatives or any(not isinstance(a, list) or not a or any(not isinstance(x, str) or not x for x in a) for a in alternatives):
                eligible = False
                continue
            b, c = pairs.get((qid, "B")), pairs.get((qid, "C"))
            if not b or not c or any(b.get(k) is None or b.get(k) != c.get(k) for k in pairing_fields):
                eligible = False
        if any(r.get("scheme") not in ("A", "B", "C") or r.get("human_review_status") != "complete" or
               r.get("status") not in ("complete", "failed", "not_applicable") or
               not isinstance(r.get("ranked_evidence_refs"), list) or any(not isinstance(x, str) for x in r.get("ranked_evidence_refs", [])) for r in results):
            eligible = False
        by_id = {q.get("id", q.get("question_id")): q for q in questions}
        if any(r["scheme"] == "A" and by_id[r["question_id"]].get("category") != "numeric" for r in results):
            eligible = False
        if eligible:
            scores = {}
            for scheme in ("B", "C"):
                recalls, complete, failed, not_applicable = [], 0, 0, 0
                for q in questions:
                    r = pairs[(q.get("id", q.get("question_id")), scheme)]
                    if r["status"] == "not_applicable":
                        not_applicable += 1
                        continue
                    if r["status"] == "failed":
                        failed += 1
                    hits = set(r["ranked_evidence_refs"][:5]) if r["status"] == "complete" else set()
                    fractions = [len(set(alt) & hits) / len(set(alt)) for alt in q["required_evidence_sets"]]
                    recalls.append(max(fractions))
                    complete += int(any(set(alt).issubset(hits) for alt in q["required_evidence_sets"]))
                scores[scheme] = {"denominator": len(recalls), "macro_required_block_recall_at_5": sum(recalls) / len(recalls) if recalls else None,
                                  "complete_set_hits": complete, "failed": failed, "not_applicable": not_applicable}
            output = {"status": "scored_retrieval_only", "question_count": len(questions), "scores": scores,
                      "reason": "Other quality, cost and semantic criteria require separate human adjudication."}
    with args.output.open("x", encoding="utf-8") as file:
        json.dump(output, file, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    main()
