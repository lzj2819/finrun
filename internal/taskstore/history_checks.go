package taskstore

import (
	"context"
	"encoding/json"
	"errors"
	"finrun/internal/history"
)

func (s *Store) BeginHistoryCheck(ctx context.Context, owner, id, trigger string) (HistoryCheck, bool, error) {
	if trigger != "create" && trigger != "manual" && trigger != "startup" && trigger != "scheduled" {
		return HistoryCheck{}, false, ErrInvalid
	}
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return HistoryCheck{}, false, err
	}
	defer tx.Rollback(ctx)
	if _, err = s.lockMeta(ctx, tx); err != nil {
		return HistoryCheck{}, false, err
	}
	m, err := s.historyMonitorForUpdate(ctx, tx, owner, id)
	if err != nil {
		return HistoryCheck{}, false, err
	}
	bootstrap, err := migrationBootstrap(ctx, tx, id, "")
	if err != nil {
		return HistoryCheck{}, false, err
	}
	if (!m.Enabled && !(bootstrap && trigger == "create")) || m.RemovedAt != nil {
		return HistoryCheck{}, false, ErrMonitorDisabled
	}
	_, currentPolicy := HistoryMonitorConfig()
	if m.ConfigHash != currentPolicy {
		return HistoryCheck{}, false, ErrConflict
	}
	c, err := scanHistoryJSON[HistoryCheck](tx.QueryRow(ctx, `SELECT to_jsonb(c) FROM app.history_monitor_checks c WHERE monitor_id=$1 AND finished_at IS NULL`, id))
	if err == nil {
		return c, false, nil
	}
	if !errors.Is(err, ErrNotFound) {
		return c, false, err
	}
	if trigger == "manual" {
		var cooling bool
		if err = tx.QueryRow(ctx, `SELECT EXISTS(SELECT 1 FROM app.history_monitor_checks c JOIN app.history_monitors m ON m.id=c.monitor_id WHERE m.deployment=$1 AND m.owner_id=$2 AND m.market=$3 AND m.security_id=$4 AND c.trigger IN ('manual','create') AND c.started_at>clock_timestamp()-interval '60 seconds')`, s.deployment, owner, m.Market, m.SecurityID).Scan(&cooling); err != nil {
			return c, false, err
		}
		if cooling {
			return c, false, ErrCheckCooldown
		}
	}
	var queued int
	if err = tx.QueryRow(ctx, `SELECT count(*) FROM app.runs WHERE deployment=$1 AND status='queued'`, s.deployment).Scan(&queued); err != nil {
		return c, false, err
	}
	if queued >= QueueCapacity {
		return c, false, ErrQueueFull
	}
	cid, err := newID("hc_")
	if err != nil {
		return c, false, err
	}
	rid, err := newID("h_")
	if err != nil {
		return c, false, err
	}
	code := m.Code
	hint := ""
	if m.Market == "CN" {
		hint = m.Exchange
		code += "." + hint
	}
	request := HistoryRequest{Market: m.Market, Code: code, Refresh: true}
	raw, _ := json.Marshal(request)
	checkBudget := BudgetFor("history_check")
	_, err = tx.Exec(ctx, `INSERT INTO app.runs(id,deployment,owner_id,request_key,input_hash,company_code,exchange_hint,source_mode,status,input_contract,pipeline_kind,market,history_request,origin,monitor_id,active_budget_us,model_budget_limit) VALUES($1,$2,$3,$4,$5,$6,$7,'online','queued','history.1','history_check',$8,$9::jsonb,'monitor',$10,$11,$12)`, rid, s.deployment, owner, "history-check:"+cid, digest(string(raw)+"\x00"+cid), m.Code, hint, m.Market, string(raw), id, checkBudget.ActiveUS, checkBudget.ModelSends)
	if err != nil {
		return c, false, err
	}
	_, err = tx.Exec(ctx, `INSERT INTO app.history_monitor_checks(id,monitor_id,trigger,data_operation_id,check_run_id) VALUES($1,$2,$3,'',$4)`, cid, id, trigger, rid)
	if err != nil {
		return c, false, err
	}
	if bootstrap && trigger == "create" {
		if _, err = tx.Exec(ctx, `UPDATE app.history_monitor_migrations SET check_id=$2,updated_at=clock_timestamp() WHERE monitor_id=$1 AND status='checking' AND check_id=''`, id, cid); err != nil {
			return c, false, err
		}
	}
	if _, err = tx.Exec(ctx, `UPDATE app.history_monitors SET pending_trigger='',updated_at=clock_timestamp() WHERE id=$1`, id); err != nil {
		return c, false, err
	}
	if err = event(ctx, tx, rid, "queued", map[string]string{"pipeline_kind": "history_check", "monitor_id": id, "check_id": cid, "model_policy": "forbidden"}); err != nil {
		return c, false, err
	}
	if err = historyMonitorEvent(ctx, tx, id, "check:"+cid, "check_started", "", rid, "", map[string]string{"check_id": cid, "trigger": trigger}); err != nil {
		return c, false, err
	}
	c, err = scanHistoryJSON[HistoryCheck](tx.QueryRow(ctx, `SELECT to_jsonb(c) FROM app.history_monitor_checks c WHERE id=$1`, cid))
	if err != nil {
		return c, false, err
	}
	return c, true, tx.Commit(ctx)
}
func (s *Store) OpenHistoryChecks(ctx context.Context) ([]HistoryCheck, error) {
	rows, err := s.pool.Query(ctx, `SELECT to_jsonb(c) FROM app.history_monitor_checks c JOIN app.history_monitors m ON m.id=c.monitor_id WHERE m.deployment=$1 AND c.finished_at IS NULL ORDER BY c.started_at,c.id LIMIT 100`, s.deployment)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	out := []HistoryCheck{}
	for rows.Next() {
		c, err := scanHistoryJSON[HistoryCheck](rows)
		if err != nil {
			return nil, err
		}
		out = append(out, c)
	}
	return out, rows.Err()
}

type HistoryObservation struct {
	PeriodEnd     string
	EffectiveHash string
	SignalHash    string
	FrozenRef     string
	FrozenSize    int
	State         string
	Rules         json.RawMessage
	ErrorCode     string
}

func (s *Store) FinishHistoryCheck(ctx context.Context, checkID string, in HistoryObservation) (HistoryMonitorVersion, error) {
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return HistoryMonitorVersion{}, err
	}
	defer tx.Rollback(ctx)
	if _, err = s.lockMeta(ctx, tx); err != nil {
		return HistoryMonitorVersion{}, err
	}
	c, err := scanHistoryJSON[HistoryCheck](tx.QueryRow(ctx, `SELECT to_jsonb(c) FROM app.history_monitor_checks c JOIN app.history_monitors m ON m.id=c.monitor_id WHERE c.id=$1 AND m.deployment=$2`, checkID, s.deployment))
	if err != nil {
		return HistoryMonitorVersion{}, err
	}
	var owner string
	if err = tx.QueryRow(ctx, `SELECT owner_id FROM app.history_monitors WHERE id=$1`, c.MonitorID).Scan(&owner); err != nil {
		return HistoryMonitorVersion{}, err
	}
	m, err := s.historyMonitorForUpdate(ctx, tx, owner, c.MonitorID)
	if err != nil {
		return HistoryMonitorVersion{}, err
	}
	if err = tx.QueryRow(ctx, `SELECT status FROM app.history_monitor_checks WHERE id=$1 FOR UPDATE`, checkID).Scan(&c.Status); err != nil {
		return HistoryMonitorVersion{}, err
	}
	if c.Status != "running" {
		if c.VersionID != "" {
			return scanHistoryJSON[HistoryMonitorVersion](tx.QueryRow(ctx, `SELECT to_jsonb(v) FROM app.history_monitor_versions v WHERE id=$1`, c.VersionID))
		}
		return HistoryMonitorVersion{}, nil
	}
	run, err := scanRun(tx.QueryRow(ctx, `SELECT `+runCols+` FROM app.runs WHERE deployment=$1 AND owner_id=$2 AND id=$3 FOR UPDATE`, s.deployment, owner, c.RunID))
	if err != nil {
		return HistoryMonitorVersion{}, err
	}
	if run.PipelineKind != "history_check" || run.ModelBudgetUsed != 0 || (run.Status != "succeeded" && run.Status != "failed" && run.Status != "cancelled") {
		return HistoryMonitorVersion{}, ErrConflict
	}
	if err = quiescent(ctx, tx, run.ID); err != nil {
		return HistoryMonitorVersion{}, err
	}
	if in.ErrorCode != "" || run.Status != "succeeded" {
		code := in.ErrorCode
		if code == "" {
			code = "HISTORY_CHECK_FAILED"
		}
		_, err = tx.Exec(ctx, `UPDATE app.history_monitor_checks SET status='failed',finished_at=clock_timestamp(),execution_exited=true,error_code=$2 WHERE id=$1`, checkID, code)
		if err != nil {
			return HistoryMonitorVersion{}, err
		}
		_, err = tx.Exec(ctx, `UPDATE app.history_monitors SET last_checked_at=clock_timestamp(),last_error_code=$2,last_error_at=clock_timestamp(),updated_at=clock_timestamp() WHERE id=$1`, m.ID, code)
		if err != nil {
			return HistoryMonitorVersion{}, err
		}
		err = historyMonitorEvent(ctx, tx, m.ID, "check-failed:"+checkID, "check_failed", "", run.ID, "", map[string]string{"code": code})
		if err != nil {
			return HistoryMonitorVersion{}, err
		}
		return HistoryMonitorVersion{}, tx.Commit(ctx)
	}
	if !history.ValidDate(in.PeriodEnd) || !hashPattern.MatchString(in.EffectiveHash) || in.SignalHash != "" && !hashPattern.MatchString(in.SignalHash) || !hashPattern.MatchString(in.FrozenRef) || in.FrozenSize < 1 || in.FrozenRef != run.HistoryReceiptRef || (in.State != "ready" && in.State != "eligibility_unconfirmed" && in.State != "financial_display_only") {
		return HistoryMonitorVersion{}, ErrInvalid
	}
	if in.State == "ready" {
		p, err := ParseHistoryRules(in.Rules)
		if err != nil || p.EffectiveHash != in.EffectiveHash || in.SignalHash != "" && p.SignalHash != in.SignalHash {
			return HistoryMonitorVersion{}, ErrInvalid
		}
	}
	var latest HistoryMonitorVersion
	if m.LatestDiscovered != "" {
		latest, err = scanHistoryJSON[HistoryMonitorVersion](tx.QueryRow(ctx, `SELECT to_jsonb(v) FROM app.history_monitor_versions v WHERE id=$1`, m.LatestDiscovered))
		if err != nil {
			return latest, err
		}
	}
	// Version identity is the business signal; the data fingerprint only
	// audits why a signal changed. A pre-v11 row with an empty signal falls
	// back to its effective hash until an identical observation backfills it.
	signalKey := in.SignalHash
	if signalKey == "" {
		signalKey = in.EffectiveHash
	}
	latestSignal := latest.SignalHash
	if latestSignal == "" {
		latestSignal = latest.EffectiveHash
	}
	var v HistoryMonitorVersion
	// sameLegacyData: a pre-v11 row audited only by its effective hash plus an
	// identical post-upgrade observation — reuse and backfill, never re-mint.
	sameLegacyData := latest.ID != "" && latest.SignalHash == "" && in.SignalHash != "" && latest.EffectiveHash == in.EffectiveHash && latest.State == in.State
	if latest.ID != "" && (sameLegacyData || latestSignal == signalKey && latest.State == in.State) {
		v = latest
		if in.SignalHash != "" && latest.SignalHash == "" {
			if _, err = tx.Exec(ctx, `UPDATE app.history_monitor_versions SET signal_hash=$2 WHERE id=$1 AND signal_hash=''`, latest.ID, in.SignalHash); err != nil {
				return v, err
			}
			v.SignalHash = in.SignalHash
		}
		if latest.EffectiveHash != in.EffectiveHash {
			if err = historyMonitorEvent(ctx, tx, m.ID, "data-revision:"+checkID, "data_revision_no_signal", v.ID, run.ID, "", map[string]any{"signal_hash": in.SignalHash, "effective_hash": in.EffectiveHash, "previous_effective_hash": latest.EffectiveHash}); err != nil {
				return v, err
			}
		}
	} else {
		observationHash := digest(signalKey + "\x00" + in.State + "\x00" + latest.ID)
		v, err = scanHistoryJSON[HistoryMonitorVersion](tx.QueryRow(ctx, `SELECT to_jsonb(v) FROM app.history_monitor_versions v WHERE monitor_id=$1 AND observation_hash=$2`, m.ID, observationHash))
		if errors.Is(err, ErrNotFound) {
			vid, e := newID("hv_")
			if e != nil {
				return v, e
			}
			var seq int
			if err = tx.QueryRow(ctx, `SELECT coalesce(max(period_seq),0)+1 FROM app.history_monitor_versions WHERE monitor_id=$1 AND period_end=$2::date`, m.ID, in.PeriodEnd).Scan(&seq); err != nil {
				return v, err
			}
			_, err = tx.Exec(ctx, `INSERT INTO app.history_monitor_versions(id,monitor_id,period_end,period_seq,observation_hash,effective_hash,signal_hash,frozen_input_ref,frozen_input_size,state,rule_projection) VALUES($1,$2,$3::date,$4,$5,$6,$7,$8,$9,$10,$11::jsonb)`, vid, m.ID, in.PeriodEnd, seq, observationHash, in.EffectiveHash, in.SignalHash, in.FrozenRef, in.FrozenSize, in.State, historyRulesJSON(in.Rules))
			if err != nil {
				return v, err
			}
			v, err = scanHistoryJSON[HistoryMonitorVersion](tx.QueryRow(ctx, `SELECT to_jsonb(v) FROM app.history_monitor_versions v WHERE id=$1`, vid))
			if err != nil {
				return v, err
			}
			if err = historyMonitorEvent(ctx, tx, m.ID, "version:"+vid, "version_discovered", vid, run.ID, "", map[string]any{"effective_hash": in.EffectiveHash, "signal_hash": in.SignalHash, "state": in.State, "period_end": in.PeriodEnd}); err != nil {
				return v, err
			}
		} else if err != nil {
			return v, err
		}
	}
	advance := latest.ID == "" || v.PeriodEnd > latest.PeriodEnd || v.PeriodEnd == latest.PeriodEnd && v.Sequence >= latest.Sequence
	_, err = tx.Exec(ctx, `UPDATE app.history_monitors SET last_checked_at=clock_timestamp(),last_success_at=clock_timestamp(),last_error_code='',last_error_at=NULL,last_check_state=$2,last_check_version_id=$3,latest_discovered_version_id=CASE WHEN $4 THEN $3 ELSE latest_discovered_version_id END,updated_at=clock_timestamp() WHERE id=$1`, m.ID, in.State, v.ID, advance)
	if err != nil {
		return v, err
	}
	_, err = tx.Exec(ctx, `UPDATE app.history_monitor_checks SET status='succeeded',finished_at=clock_timestamp(),execution_exited=true,version_id=$2,result_ref=$3,result_size=$4 WHERE id=$1`, checkID, v.ID, in.FrozenRef, in.FrozenSize)
	if err != nil {
		return v, err
	}
	if err = historyMonitorEvent(ctx, tx, m.ID, "check-done:"+checkID, "check_completed", v.ID, run.ID, "", map[string]any{"check_id": checkID, "effective_hash": in.EffectiveHash, "current": advance}); err != nil {
		return v, err
	}
	return v, tx.Commit(ctx)
}
func (s *Store) HistoryMonitorVersions(ctx context.Context, owner, id string) ([]HistoryMonitorVersion, error) {
	if _, err := s.GetHistoryMonitor(ctx, owner, id); err != nil {
		return nil, err
	}
	rows, err := s.pool.Query(ctx, `SELECT to_jsonb(v) FROM app.history_monitor_versions v WHERE monitor_id=$1 ORDER BY period_end DESC,period_seq DESC LIMIT 20`, id)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	out := []HistoryMonitorVersion{}
	for rows.Next() {
		v, err := scanHistoryJSON[HistoryMonitorVersion](rows)
		if err != nil {
			return nil, err
		}
		out = append(out, v)
	}
	return out, rows.Err()
}
