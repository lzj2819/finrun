package taskstore

import (
	"context"
	"encoding/json"
	"errors"

	"github.com/jackc/pgx/v5"
)

// LatestReviewerDecision locates a run's last completed reviewer accept
// operation and returns its result artifact reference. The accept effect
// persisted the review document before the workflow raised
// RESEARCH_REVIEW_STOPPED, so the reasons for stopping stay retrievable even
// though no report is published. The caller loads the bytes from the
// artifact store.
func (s *Store) LatestReviewerDecision(ctx context.Context, owner, runID string) (string, int, error) {
	var ownerCheck string
	if err := s.pool.QueryRow(ctx, `SELECT owner_id FROM app.runs WHERE id=$1 AND deployment=$2`, runID, s.deployment).Scan(&ownerCheck); err != nil {
		if errors.Is(err, pgx.ErrNoRows) {
			return "", 0, ErrNotFound
		}
		return "", 0, err
	}
	if ownerCheck != owner {
		return "", 0, ErrNotFound
	}
	var ref string
	var size int
	err := s.pool.QueryRow(ctx, `SELECT o.result_ref, a.size_bytes FROM app.operations o JOIN app.artifacts a ON a.run_id=o.run_id AND a.sha256=o.result_ref WHERE o.run_id=$1 AND starts_with(o.logical_key, 'r_accept_reviewer_') AND o.status='completed' ORDER BY o.created_at DESC LIMIT 1`, runID).Scan(&ref, &size)
	if errors.Is(err, pgx.ErrNoRows) {
		return "", 0, ErrNotFound
	}
	if err != nil {
		return "", 0, err
	}
	if !hashPattern.MatchString(ref) || size <= 0 {
		return "", 0, ErrConflict
	}
	return ref, size, nil
}

// RecordReviewBlocked journals why a review-stopped run stopped: the reviewer's
// objections, projected for human review. Display-only — the stop semantics and
// the unpublished report stay exactly as they were.
func (s *Store) RecordReviewBlocked(ctx context.Context, owner, runID string, payload any) error {
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return err
	}
	defer tx.Rollback(ctx)
	var ownerCheck string
	if err = tx.QueryRow(ctx, `SELECT owner_id FROM app.runs WHERE id=$1 AND deployment=$2 AND owner_id=$3`, runID, s.deployment, owner).Scan(&ownerCheck); err != nil {
		if errors.Is(err, pgx.ErrNoRows) {
			return ErrNotFound
		}
		return err
	}
	if err = event(ctx, tx, runID, "review_blocked", payload); err != nil {
		return err
	}
	return tx.Commit(ctx)
}

// MarshalReviewObjections extracts the stop-visible summary from a persisted
// accept-result artifact: every decision carrying at least one objection.
func MarshalReviewObjections(raw []byte) (map[string]any, error) {
	var wrapper struct {
		Document json.RawMessage `json:"document"`
	}
	if err := json.Unmarshal(raw, &wrapper); err != nil {
		return nil, err
	}
	source := raw
	if len(wrapper.Document) > 0 {
		source = wrapper.Document
	}
	var review struct {
		Status   string `json:"status"`
		Decisions []struct {
			TargetID   string `json:"target_id"`
			Decision   string `json:"decision"`
			ReasonCode string `json:"reason_code"`
			Objections []struct {
				Kind         string   `json:"kind"`
				Check        string   `json:"check"`
				FactIDs      []string `json:"fact_ids"`
				StatementIDs []string `json:"statement_ids"`
				Action       string   `json:"action"`
				OptionID     *string  `json:"option_id"`
			} `json:"objections"`
		} `json:"decisions"`
	}
	if err := json.Unmarshal(source, &review); err != nil {
		return nil, err
	}
	blocked := []map[string]any{}
	for _, decision := range review.Decisions {
		for _, objection := range decision.Objections {
			row := map[string]any{
				"review_target": decision.TargetID, "model_decision": decision.Decision,
				"objection_kind": objection.Kind, "check": objection.Check,
				"action": objection.Action, "fact_ids": objection.FactIDs, "statement_ids": objection.StatementIDs,
			}
			if objection.OptionID != nil {
				row["option_id"] = *objection.OptionID
			}
			blocked = append(blocked, row)
		}
	}
	return map[string]any{"reason_code": "RESEARCH_REVIEW_STOPPED", "review_status": review.Status,
		"blocked": blocked, "note": "审查终止：以下结论被标记，需人工复核；报告未发布。"}, nil
}
