package taskstore

import (
	"context"
	"encoding/json"
	"errors"
	"time"
)

// Retry creates a fresh analysis, not an attempt/checkpoint resume. Frozen
// source objects are inherited; model operations and budget are never copied.
func (s *Store) RetryHistory(ctx context.Context, owner, parent, key string) (Run, bool, error) {
	if !idPattern.MatchString(key) {
		return Run{}, false, ErrInvalid
	}
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return Run{}, false, err
	}
	defer tx.Rollback(ctx)
	if _, err = s.lockMeta(ctx, tx); err != nil {
		return Run{}, false, err
	}
	old, err := scanRun(tx.QueryRow(ctx, `SELECT `+runCols+` FROM app.runs WHERE deployment=$1 AND owner_id=$2 AND id=$3 AND input_contract='history.1' AND pipeline_kind='history_research' FOR UPDATE`, s.deployment, owner, parent))
	if err != nil {
		return Run{}, false, err
	}
	existing, err := scanRun(tx.QueryRow(ctx, `SELECT `+runCols+` FROM app.runs WHERE deployment=$1 AND owner_id=$2 AND request_key=$3 AND input_contract='history.1' AND pipeline_kind='history_research'`, s.deployment, owner, key))
	if err == nil {
		if existing.RetryOf != parent {
			return Run{}, false, ErrConflict
		}
		return existing, false, nil
	}
	if !errors.Is(err, ErrNotFound) {
		return Run{}, false, err
	}
	// Frozen retry is also the only exit for a run blocked on an unknown
	// model result: such runs are interrupted with a recovery block reason and
	// can never be resumed. The original operation is never re-sent; the retry
	// is a fresh run over the same frozen input with a fresh budget.
	if old.SnapshotRef == "" {
		return Run{}, false, ErrConflict
	}
	if old.Status != "failed" && !(old.Status == "interrupted" && old.RecoveryBlockReason != "") {
		return Run{}, false, ErrConflict
	}
	if err = quiescent(ctx, tx, parent); err != nil {
		return Run{}, false, err
	}
	var oldRequest HistoryRequest
	if err := json.Unmarshal(old.HistoryRequest, &oldRequest); err != nil {
		return Run{}, false, err
	}
	if oldRequest.InvestigationParent != nil && oldRequest.InvestigationInputRef != nil {
		_, err = s.latestInvestigation(ctx, tx, owner, *oldRequest.InvestigationParent,
			oldRequest.InvestigationInputRef.SHA256, true)
		if err == nil {
			return Run{}, false, ErrConflict
		}
		if !errors.Is(err, ErrNotFound) {
			return Run{}, false, err
		}
	}
	existing, err = scanRun(tx.QueryRow(ctx, `SELECT `+runCols+` FROM app.runs WHERE deployment=$1 AND owner_id=$2 AND retry_of=$3 AND status IN ('queued','starting','running','paused','interrupted') ORDER BY created_at DESC LIMIT 1`, s.deployment, owner, parent))
	if err == nil {
		return Run{}, false, ErrConflict
	}
	if !errors.Is(err, ErrNotFound) {
		return Run{}, false, err
	}
	var size, count int
	if err = tx.QueryRow(ctx, `SELECT size_bytes FROM app.artifacts WHERE run_id=$1 AND sha256=$2`, parent, old.SnapshotRef).Scan(&size); err != nil {
		return Run{}, false, ErrConflict
	}
	if size <= 0 {
		return Run{}, false, ErrConflict
	}
	if err = tx.QueryRow(ctx, `SELECT count(*) FROM app.runs WHERE deployment=$1 AND status='queued'`, s.deployment).Scan(&count); err != nil {
		return Run{}, false, err
	}
	if count >= QueueCapacity {
		return Run{}, false, ErrQueueFull
	}
	id, err := newID("r_")
	if err != nil {
		return Run{}, false, err
	}
	request := HistoryRequest{Market: old.Market, Code: old.CompanyCode, QueryID: parent, ModelLimit: oldRequest.ModelLimit}
	if oldRequest.InvestigationInputRef != nil {
		request = HistoryRequest{Market: old.Market, Code: old.CompanyCode,
			InvestigationInputRef: oldRequest.InvestigationInputRef, InvestigationSourceMode: old.SourceMode,
			InvestigationParent: oldRequest.InvestigationParent}
	}
	if old.Market == "CN" && old.ExchangeHint != "" {
		request.Code += "." + old.ExchangeHint
	}
	rawRequest, _ := json.Marshal(request)
	researchBudget := BudgetFor("history_research")
	if old.ModelBudgetLimit == 4 || old.ModelBudgetLimit == 5 {
		researchBudget.ModelSends = old.ModelBudgetLimit
	}
	if request.InvestigationInputRef != nil {
		researchBudget = BudgetFor("history_investigation")
	}
	_, err = tx.Exec(ctx, `INSERT INTO app.runs(id,deployment,owner_id,request_key,input_hash,company_code,source_mode,exchange_hint,status,retry_of,frozen_input_ref,frozen_input_size,input_contract,pipeline_kind,market,history_request,active_budget_us,model_budget_limit) VALUES($1,$2,$3,$4,$5,$6,$7,$8,'queued',$9,$10,$11,'history.1','history_research',$12,$13::jsonb,$14,$15)`, id, s.deployment, owner, key, digest("history-retry\x00"+parent), old.CompanyCode, old.SourceMode, old.ExchangeHint, parent, old.SnapshotRef, size, old.Market, string(rawRequest), researchBudget.ActiveUS, researchBudget.ModelSends)
	if err != nil {
		return Run{}, false, err
	}
	// Source ownership is rebound by FreezeInherited during the new fetch. No
	// model responses, operations or checkpoint state are copied.
	payload := map[string]any{"retry_of": parent, "original_snapshot_ref": old.SnapshotRef, "source_mode": old.SourceMode, "fresh_model_budget": researchBudget.ModelSends, "fresh_active_budget_us": researchBudget.ActiveUS, "checkpoint_copied": false}
	if err = event(ctx, tx, id, "retry_created", payload); err != nil {
		return Run{}, false, err
	}
	if old.RecoveryBlockReason != "" {
		if err = event(ctx, tx, parent, "unknown_model_acknowledged", map[string]any{"recovery_block_reason": old.RecoveryBlockReason, "retry_run_id": id, "acknowledged_at": time.Now().UTC()}); err != nil {
			return Run{}, false, err
		}
	}
	if err = event(ctx, tx, parent, "retry_linked", map[string]string{"run_id": id, "request_key": key}); err != nil {
		return Run{}, false, err
	}
	out, err := scanRun(tx.QueryRow(ctx, `SELECT `+runCols+` FROM app.runs WHERE id=$1`, id))
	if err != nil {
		return Run{}, false, err
	}
	return out, true, tx.Commit(ctx)
}
