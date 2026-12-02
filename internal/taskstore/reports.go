package taskstore

import (
	"context"
	"encoding/json"
	"errors"
	"maps"
	"time"

	"github.com/jackc/pgx/v5"
)

const reportCols = `run_id,attempt_id,epoch,json_ref,markdown_ref,snapshot_ref,quality,model_ref,published_at,rule_states,comparison_scope,comparison_baseline_report_id,history_rule_projection`

func scanReport(row pgx.Row) (Report, error) {
	var r Report
	err := row.Scan(&r.RunID, &r.AttemptID, &r.Epoch, &r.JSONRef, &r.MarkdownRef, &r.SnapshotRef, &r.Quality, &r.ModelRef, &r.PublishedAt, &r.RuleStates, &r.ComparisonScope, &r.ComparisonBaselineReportID, &r.HistoryRules)
	if errors.Is(err, pgx.ErrNoRows) {
		err = ErrNotFound
	}
	return r, err
}

func validReport(in ReportInput) bool {
	return hashPattern.MatchString(in.JSONRef) && hashPattern.MatchString(in.MarkdownRef) && hashPattern.MatchString(in.SnapshotRef) && hashPattern.MatchString(in.ModelRef) && (in.Quality == "complete" || in.Quality == "partial") && ((len(in.RuleStates) == 0 && in.ComparisonScope == "") || validRuleProjection(in.RuleStates, in.ComparisonScope)) && (in.ComparisonBaselineReportID == "" || idPattern.MatchString(in.ComparisonBaselineReportID))
}

func candidate(ctx context.Context, tx pgx.Tx, runID string) (Report, error) {
	// Candidates do not have a publication timestamp. Their creation time is
	// internal only and is never returned by the public report read path.
	return scanReport(tx.QueryRow(ctx, `SELECT run_id,attempt_id,epoch,json_ref,markdown_ref,snapshot_ref,quality,model_ref,created_at,rule_states,comparison_scope,comparison_baseline_report_id,history_rule_projection FROM app.report_candidates WHERE run_id=$1`, runID))
}

func sameReport(r Report, in ReportInput) bool {
	return r.JSONRef == in.JSONRef && r.MarkdownRef == in.MarkdownRef && r.SnapshotRef == in.SnapshotRef && r.Quality == in.Quality && r.ModelRef == in.ModelRef && sameRuleStates(r.RuleStates, in.RuleStates) && r.ComparisonScope == in.ComparisonScope && r.ComparisonBaselineReportID == in.ComparisonBaselineReportID && historyRulesEqual(r.HistoryRules, in.HistoryRules)
}

func sameReportInput(a, b ReportInput) bool {
	return a.JSONRef == b.JSONRef && a.MarkdownRef == b.MarkdownRef && a.SnapshotRef == b.SnapshotRef && a.Quality == b.Quality && a.ModelRef == b.ModelRef && sameRuleStates(a.RuleStates, b.RuleStates) && a.ComparisonScope == b.ComparisonScope && a.ComparisonBaselineReportID == b.ComparisonBaselineReportID && historyRulesEqual(a.HistoryRules, b.HistoryRules)
}

// StageReport saves one immutable, checked candidate. It does not publish a
// report or release the execution slot while the worker may still be alive.
func (s *Store) StageReport(ctx context.Context, id, token string, in ReportInput) error {
	if !validReport(in) {
		return ErrInvalid
	}
	return s.writeAttempt(ctx, id, token, func(tx pgx.Tx, a Attempt) error {
		if a.Run.InputContract == HistoryContract && a.Run.VersionPins.WorkflowVersion != "finrun-investigation-agent.1.0" {
			if _, err := ParseHistoryRules(in.HistoryRules); err != nil {
				return err
			}
		} else if !historyRulesEqual(in.HistoryRules, nil) {
			return ErrInvalid
		}
		if in.ComparisonBaselineReportID != a.Run.ComparisonBaselineReportID || (a.Run.Origin == "monitor" && a.Run.InputContract != "history.1" && !validRuleProjection(in.RuleStates, in.ComparisonScope)) {
			return ErrConflict
		}
		if a.Run.ControlIntent == "cancel" {
			return ErrCancelRequested
		}
		if a.Run.ControlIntent == "pause" {
			var approved bool
			if err := tx.QueryRow(ctx, `SELECT EXISTS(SELECT 1 FROM app.steps WHERE run_id=$1 AND step_id='propose' AND attempt_id=$2 AND epoch=$3 AND status='granted')`, a.RunID, a.ID, a.Epoch).Scan(&approved); err != nil {
				return err
			}
			if !approved {
				return ErrPauseRequested
			}
		}
		if a.Status != "running" || a.Run.Status != "running" || a.Run.SnapshotRef != in.SnapshotRef {
			return ErrConflict
		}
		for _, ref := range []string{in.JSONRef, in.MarkdownRef, in.SnapshotRef, in.ModelRef} {
			if err := checkArtifact(ctx, tx, a.RunID, ref); err != nil {
				return err
			}
		}
		var validModel bool
		if err := tx.QueryRow(ctx, `SELECT EXISTS(SELECT 1 FROM app.operations WHERE run_id=$1 AND kind='model' AND status='completed' AND execution_exited AND result_ref=$2)`, a.RunID, in.ModelRef).Scan(&validModel); err != nil {
			return err
		}
		if !validModel {
			return ErrConflict
		}
		old, err := candidate(ctx, tx, a.RunID)
		if err == nil {
			if !sameReport(old, in) {
				return ErrConflict
			}
			if old.AttemptID == id && old.Epoch == a.Epoch {
				return nil
			}
			if a.Run.VersionPins == (VersionPins{}) {
				return ErrIncompatible
			}
			var oldExited bool
			if err = tx.QueryRow(ctx, `SELECT status='exited' FROM app.attempts WHERE id=$1 AND run_id=$2`, old.AttemptID, a.RunID).Scan(&oldExited); err != nil {
				return err
			}
			if !oldExited {
				return ErrConflict
			}
			_, err = tx.Exec(ctx, `UPDATE app.report_candidates SET attempt_id=$2,epoch=$3 WHERE run_id=$1`, a.RunID, id, a.Epoch)
			return err
		}
		if !errors.Is(err, ErrNotFound) {
			return err
		}
		if _, err = tx.Exec(ctx, `INSERT INTO app.report_candidates(run_id,attempt_id,epoch,json_ref,markdown_ref,snapshot_ref,quality,model_ref,rule_states,comparison_scope,comparison_baseline_report_id,history_rule_projection) VALUES($1,$2,$3,$4,$5,$6,$7,$8,$9::jsonb,$10,$11,$12::jsonb)`, a.RunID, id, a.Epoch, in.JSONRef, in.MarkdownRef, in.SnapshotRef, in.Quality, in.ModelRef, ruleJSON(in.RuleStates), in.ComparisonScope, in.ComparisonBaselineReportID, historyRulesJSON(in.HistoryRules)); err != nil {
			return err
		}
		return event(ctx, tx, a.RunID, "report_candidate_staged", map[string]string{"json_ref": in.JSONRef, "markdown_ref": in.MarkdownRef, "quality": in.Quality})
	})
}

func sameExitProof(a, b ExitProof) bool {
	return a.ContainerID == b.ContainerID && a.WorkerExited == b.WorkerExited && a.WorkerRemoved == b.WorkerRemoved && a.ExitedAt.Equal(b.ExitedAt) && a.ExitCode == b.ExitCode && a.ErrorCode == b.ErrorCode
}

// CompleteReportAttempt is the single publication transaction. Its caller is
// the trusted Docker controller after inspecting worker and all child effects.
// It cannot be exposed as a worker callback or a public HTTP mutation.
func (s *Store) CompleteReportAttempt(ctx context.Context, id, token string, proof ExitProof) error {
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return err
	}
	defer tx.Rollback(ctx)
	active, err := s.lockMeta(ctx, tx)
	if err != nil {
		return err
	}
	monitor, err := s.lockPublicationMonitor(ctx, tx, id)
	if err != nil {
		return err
	}
	historyMonitor, err := s.lockHistoryPublicationMonitor(ctx, tx, id)
	if err != nil {
		return err
	}
	a, err := s.identity(ctx, tx, id, token)
	if err != nil {
		return err
	}
	if a.Epoch != a.Run.Epoch {
		return ErrUnauthorized
	}
	if a.Run.ControlIntent != "" {
		return controlError(a.Run.ControlIntent)
	}
	if a.Run.Status == "succeeded" {
		r, e := scanReport(tx.QueryRow(ctx, `SELECT `+reportCols+` FROM app.reports WHERE run_id=$1`, a.RunID))
		if e != nil {
			return e
		}
		if a.Status != "exited" || r.AttemptID != id || r.Epoch != a.Epoch {
			return ErrUnauthorized
		}
		var raw []byte
		if e = tx.QueryRow(ctx, `SELECT exit_proof FROM app.attempts WHERE id=$1`, id).Scan(&raw); e != nil {
			return e
		}
		var saved ExitProof
		if e = json.Unmarshal(raw, &saved); e != nil {
			return e
		}
		if !sameExitProof(saved, proof) {
			return ErrConflict
		}
		return nil
	}
	if active != id || a.Status != "running" || a.Run.Status != "running" {
		return ErrConflict
	}
	if !proof.WorkerExited || !proof.WorkerRemoved || proof.ContainerID == "" || proof.ContainerID != a.WorkerID || proof.ExitedAt.IsZero() || proof.ExitedAt.After(time.Now().Add(time.Second)) || proof.ExitCode != 0 || proof.ErrorCode != "" || a.StartedAt == nil || proof.ExitedAt.Before(*a.StartedAt) {
		return ErrConflict
	}
	var pending int
	if err = tx.QueryRow(ctx, `SELECT count(*) FROM app.operations WHERE run_id=$1 AND (NOT execution_exited OR status IN ('running','unknown'))`, a.RunID).Scan(&pending); err != nil {
		return err
	}
	if pending != 0 {
		return ErrConflict
	}
	r, err := candidate(ctx, tx, a.RunID)
	if err != nil {
		return err
	}
	if r.AttemptID != id || r.Epoch != a.Epoch || r.SnapshotRef != a.Run.SnapshotRef {
		return ErrConflict
	}
	for _, ref := range []string{r.JSONRef, r.MarkdownRef, r.SnapshotRef, r.ModelRef} {
		if err = checkArtifact(ctx, tx, a.RunID, ref); err != nil {
			return err
		}
	}
	exceeded, err := account(ctx, tx, a, proof.ExitedAt, "publish")
	if err != nil {
		return err
	}
	if exceeded {
		// Retain the elapsed watermark even though no report can be published.
		if err = tx.Commit(ctx); err != nil {
			return err
		}
		return ErrBudget
	}
	if err := requireTransition(a.Run.Status, "succeeded", a.Run.InputContract); err != nil {
		return err
	}
	raw, err := json.Marshal(proof)
	if err != nil {
		return err
	}
	if _, err = tx.Exec(ctx, `INSERT INTO app.reports(run_id,attempt_id,epoch,json_ref,markdown_ref,snapshot_ref,quality,model_ref,rule_states,comparison_scope,comparison_baseline_report_id,history_rule_projection) VALUES($1,$2,$3,$4,$5,$6,$7,$8,$9::jsonb,$10,$11,$12::jsonb)`, a.RunID, id, a.Epoch, r.JSONRef, r.MarkdownRef, r.SnapshotRef, r.Quality, r.ModelRef, ruleJSON(r.RuleStates), r.ComparisonScope, r.ComparisonBaselineReportID, historyRulesJSON(r.HistoryRules)); err != nil {
		return err
	}
	if _, err = tx.Exec(ctx, `UPDATE app.attempts SET status='exited',exited_at=$2,exit_proof=$3::jsonb WHERE id=$1`, id, proof.ExitedAt, string(raw)); err != nil {
		return err
	}
	if _, err = tx.Exec(ctx, `UPDATE app.runs SET status='succeeded',report_ref=$2,report_quality=$3 WHERE id=$1`, a.RunID, r.JSONRef, r.Quality); err != nil {
		return err
	}
	tag, err := tx.Exec(ctx, `UPDATE app.runtime_meta SET active_attempt_id=NULL WHERE deployment=$1 AND active_attempt_id=$2`, s.deployment, id)
	if err != nil {
		return err
	}
	if tag.RowsAffected() != 1 {
		return ErrConflict
	}
	if err = event(ctx, tx, a.RunID, "report_published", map[string]any{"attempt_id": id, "epoch": a.Epoch, "json_ref": r.JSONRef, "markdown_ref": r.MarkdownRef, "snapshot_ref": r.SnapshotRef, "quality": r.Quality, "exited": true, "removed": true}); err != nil {
		return err
	}
	if monitor != nil {
		if err = s.publishMonitor(ctx, tx, *monitor, a, r); err != nil {
			return err
		}
	}
	if historyMonitor != nil {
		if err = s.publishHistoryMonitor(ctx, tx, *historyMonitor, a, r); err != nil {
			return err
		}
	}
	return tx.Commit(ctx)
}

// GetReport exposes only committed formal reports and always applies ownership.
func (s *Store) GetReport(ctx context.Context, owner, runID string) (Report, error) {
	return scanReport(s.pool.QueryRow(ctx, `SELECT p.run_id,p.attempt_id,p.epoch,p.json_ref,p.markdown_ref,p.snapshot_ref,p.quality,p.model_ref,p.published_at,p.rule_states,p.comparison_scope,p.comparison_baseline_report_id,p.history_rule_projection FROM app.reports p JOIN app.runs r ON r.id=p.run_id WHERE r.deployment=$1 AND r.owner_id=$2 AND r.id=$3 AND r.status='succeeded' AND r.report_ref=p.json_ref`, s.deployment, owner, runID))
}

// GetReportCandidate remains owner scoped and returns immutable references,
// never a formal publication. Adoption still needs the current attempt token.
func (s *Store) GetReportCandidate(ctx context.Context, owner, runID string) (ReportInput, error) {
	var in ReportInput
	err := s.pool.QueryRow(ctx, `SELECT c.json_ref,c.markdown_ref,c.snapshot_ref,c.quality,c.model_ref,c.rule_states,c.comparison_scope,c.comparison_baseline_report_id,history_rule_projection FROM app.report_candidates c JOIN app.runs r ON r.id=c.run_id WHERE r.deployment=$1 AND r.owner_id=$2 AND r.id=$3`, s.deployment, owner, runID).Scan(&in.JSONRef, &in.MarkdownRef, &in.SnapshotRef, &in.Quality, &in.ModelRef, &in.RuleStates, &in.ComparisonScope, &in.ComparisonBaselineReportID, &in.HistoryRules)
	if errors.Is(err, pgx.ErrNoRows) {
		err = ErrNotFound
	}
	return in, err
}

func (s *Store) AdoptReportCandidate(ctx context.Context, id, token string, in ReportInput) error {
	return s.StageReport(ctx, id, token, in)
}

func sameRuleStates(a, b map[string]string) bool { return maps.Equal(a, b) }
func ruleJSON(states map[string]string) string {
	if states == nil {
		return "{}"
	}
	raw, _ := json.Marshal(states)
	return string(raw)
}
