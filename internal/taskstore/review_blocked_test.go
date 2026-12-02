package taskstore

import (
	"encoding/json"
	"errors"
	"testing"
)

// A review stop must be visible: the objections from the persisted reviewer
// accept result are journalled as a run event. Display-only; the run stays
// failed and unpublished.
func TestPostgresReviewBlockedProjection(t *testing.T) {
	ctx, s := dbStore(t)
	submitTest(t, ctx, s, "review-blocked")
	a := startPinnedTest(t, ctx, s)
	// Persist a reviewer accept result the way the fixed effect does: an
	// artifact registered to the run plus a completed accept operation.
	review := map[string]any{"accepted": true, "document": map[string]any{
		"status": "stop",
		"decisions": []map[string]any{{
			"target_id": "s_latest_scale_rev", "decision": "stop", "reason_code": "selection_bias",
			"objections": []map[string]any{{"kind": "selection_bias", "check": "coverage", "action": "stop",
				"fact_ids": []string{"f_a"}, "statement_ids": []string{"s_latest_scale_rev"}}},
		}}}}
	raw, _ := json.Marshal(review)
	if err := s.RegisterArtifacts(ctx, a.ID, a.Token, []Artifact{{SHA256: digest(string(raw)), Size: len(raw), Kind: "tool_result"}}); err != nil {
		t.Fatal(err)
	}
	if _, err := s.pool.Exec(ctx, `INSERT INTO app.operations(id,run_id,attempt_id,logical_key,physical_id,kind,input_hash,status,result_ref,execution_exited) VALUES('o_review','`+a.RunID+`',$1,'r_accept_reviewer_1','p_review','tool',$2,'completed',$3,true)`, a.ID, digest("review"), digest(string(raw))); err != nil {
		t.Fatal(err)
	}
	found, size, err := s.LatestReviewerDecision(ctx, "alice", a.RunID)
	if err != nil || found != digest(string(raw)) || size != len(raw) {
		t.Fatal("reviewer decision not located", found, size, err)
	}
	if _, _, err = s.LatestReviewerDecision(ctx, "bob", a.RunID); !errors.Is(err, ErrNotFound) {
		t.Fatal("owner bypass", err)
	}
	payload, err := MarshalReviewObjections(raw)
	if err != nil {
		t.Fatal(err)
	}
	blocked := payload["blocked"].([]map[string]any)
	if len(blocked) != 1 || blocked[0]["review_target"] != "s_latest_scale_rev" || blocked[0]["objection_kind"] != "selection_bias" {
		t.Fatal("objection not projected", blocked)
	}
	if err = s.RecordReviewBlocked(ctx, "alice", a.RunID, payload); err != nil {
		t.Fatal(err)
	}
	if err = s.RecordReviewBlocked(ctx, "bob", a.RunID, payload); !errors.Is(err, ErrNotFound) {
		t.Fatal("foreign owner accepted", err)
	}
	var events int
	if err = s.pool.QueryRow(ctx, `SELECT count(*) FROM app.run_events WHERE run_id=$1 AND kind='review_blocked'`, a.RunID).Scan(&events); err != nil || events != 1 {
		t.Fatal("review_blocked event missing", events, err)
	}
}
