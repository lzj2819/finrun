package taskstore

import (
	"context"
)

type UsageMismatch struct {
	RunID      string `json:"run_id"`
	Kind       string `json:"kind"`
	CounterUS  int64  `json:"counter_us"`
	LedgerUS   int64  `json:"ledger_us"`
	CounterOps int    `json:"counter_operations"`
	LedgerOps  int    `json:"ledger_operations"`
}

// ReconcileUsageLedgers verifies both budget counters against their ledgers:
// active time against attempt_usage (runs created before the ledger exist are
// skipped — they have no rows to compare) and model sends against the model
// operation rows. A mismatch never auto-repairs: the run is blocked from
// resuming and a budget_ledger_mismatch event is journalled for inspection.
func (s *Store) ReconcileUsageLedgers(ctx context.Context) ([]UsageMismatch, error) {
	timeRows, err := s.pool.Query(ctx, `SELECT r.id,r.active_elapsed_us,COALESCE(SUM(u.microseconds),0) FROM app.runs r JOIN app.attempts a ON a.run_id=r.id JOIN app.attempt_usage u ON u.attempt_id=a.id WHERE r.deployment=$1 GROUP BY r.id,r.active_elapsed_us HAVING r.active_elapsed_us<>COALESCE(SUM(u.microseconds),0)`, s.deployment)
	if err != nil {
		return nil, err
	}
	mismatches := []UsageMismatch{}
	for timeRows.Next() {
		var m UsageMismatch
		if err = timeRows.Scan(&m.RunID, &m.CounterUS, &m.LedgerUS); err != nil {
			timeRows.Close()
			return nil, err
		}
		m.Kind = "active_time"
		mismatches = append(mismatches, m)
	}
	timeRows.Close()
	if err = timeRows.Err(); err != nil {
		return nil, err
	}
	modelRows, err := s.pool.Query(ctx, `SELECT r.id,r.model_budget_used,count(o.id) FROM app.runs r LEFT JOIN app.operations o ON o.run_id=r.id AND o.kind='model' WHERE r.deployment=$1 GROUP BY r.id,r.model_budget_used HAVING r.model_budget_used<>count(o.id)`, s.deployment)
	if err != nil {
		return nil, err
	}
	for modelRows.Next() {
		var m UsageMismatch
		if err = modelRows.Scan(&m.RunID, &m.CounterOps, &m.LedgerOps); err != nil {
			modelRows.Close()
			return nil, err
		}
		m.Kind = "model_sends"
		mismatches = append(mismatches, m)
	}
	modelRows.Close()
	if err = modelRows.Err(); err != nil {
		return nil, err
	}
	for _, m := range mismatches {
		tx, err := s.pool.Begin(ctx)
		if err != nil {
			return nil, err
		}
		tag, err := tx.Exec(ctx, `UPDATE app.runs SET recovery_block_reason='BUDGET_LEDGER_MISMATCH' WHERE id=$1 AND recovery_block_reason=''`, m.RunID)
		if err != nil {
			tx.Rollback(ctx)
			return nil, err
		}
		if tag.RowsAffected() == 1 {
			if err = event(ctx, tx, m.RunID, "budget_ledger_mismatch", m); err != nil {
				tx.Rollback(ctx)
				return nil, err
			}
		}
		if err = tx.Commit(ctx); err != nil {
			return nil, err
		}
	}
	return mismatches, nil
}
