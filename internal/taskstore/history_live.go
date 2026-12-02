package taskstore

import (
	"context"
	"errors"
	"github.com/jackc/pgx/v5"
)

const HistoryLiveValidationScope = "history-live-20261020"
const historyLiveApproval = "docs/evidence/history-integration-approved-20261020T125331Z-b8317a.json"
const ResearchLiveValidationScope = "agent-a1-live-20261023"
const ResearchLiveApproval = "docs/evidence/agent-a1-live-approved-20261023.json"
const Research21LiveValidationScope = "agent-a21-live-20261023"
const Research21LiveApproval = "docs/evidence/agent-a21-live-approved-20261023.json"

const Research22LiveValidationScope = "agent-a22-live-20261023"
const Research22LiveApproval = "docs/evidence/agent-a22-live-approved-20261023.json"

const Research23LiveValidationScope = "agent-a23-live-20261023"
const Research23LiveApproval = "docs/evidence/agent-a23-live-approved-20261023.json"

const Research24LiveValidationScope = "agent-a24-live-20261024"
const Research24LiveApproval = "docs/evidence/agent-a24-live-approved-20261024.json"

const Research26LiveValidationScope = "agent-a26-live-20261024"
const Research26LiveApproval = "docs/evidence/agent-a26-live-approved-20261024.json"

const Research27LiveValidationScope = "agent-a27-live-20261025"
const Research27LiveApproval = "docs/evidence/agent-a27-live-approved-20261025.json"

func (s *Store) ReserveResearch27ValidationRun(ctx context.Context, id, token string) error {
	return s.reserveHistoryValidationRun(ctx, id, token, Research27LiveValidationScope, Research27LiveApproval)
}

func (s *Store) ReserveResearch26ValidationRun(ctx context.Context, id, token string) error {
	return s.reserveHistoryValidationRun(ctx, id, token, Research26LiveValidationScope, Research26LiveApproval)
}

const Research25LiveValidationScope = "agent-a25-live-20261024"
const Research25LiveApproval = "docs/evidence/agent-a25-live-approved-20261024.json"

func (s *Store) ReserveResearch25ValidationRun(ctx context.Context, id, token string) error {
	return s.reserveHistoryValidationRun(ctx, id, token, Research25LiveValidationScope, Research25LiveApproval)
}

func (s *Store) ReserveResearch24ValidationRun(ctx context.Context, id, token string) error {
	return s.reserveHistoryValidationRun(ctx, id, token, Research24LiveValidationScope, Research24LiveApproval)
}

func (s *Store) ReserveResearch23ValidationRun(ctx context.Context, id, token string) error {
	return s.reserveHistoryValidationRun(ctx, id, token, Research23LiveValidationScope, Research23LiveApproval)
}

func (s *Store) ReserveResearch22ValidationRun(ctx context.Context, id, token string) error {
	return s.reserveHistoryValidationRun(ctx, id, token, Research22LiveValidationScope, Research22LiveApproval)
}

func (s *Store) ReserveResearch21ValidationRun(ctx context.Context, id, token string) error {
	return s.reserveHistoryValidationRun(ctx, id, token, Research21LiveValidationScope, Research21LiveApproval)
}

func (s *Store) ReserveResearchValidationRun(ctx context.Context, id, token string) error {
	return s.reserveHistoryValidationRun(ctx, id, token, ResearchLiveValidationScope, ResearchLiveApproval)
}

func (s *Store) ReserveHistoryValidationRun(ctx context.Context, id, token string) error {
	return s.reserveHistoryValidationRun(ctx, id, token, HistoryLiveValidationScope, historyLiveApproval)
}
func (s *Store) reserveHistoryValidationRun(ctx context.Context, id, token, scope, approvalRef string) error {
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return err
	}
	defer tx.Rollback(ctx)
	a, err := s.authorized(ctx, tx, id, token)
	if err != nil {
		return err
	}
	if a.Run.InputContract != HistoryContract || a.Run.PipelineKind != "history_research" {
		return ErrInvalid
	}
	if _, err = tx.Exec(ctx, `INSERT INTO app.history_live_validation_budget(scope,max_runs,max_sends,approval_ref) VALUES($1,3,21,$2) ON CONFLICT DO NOTHING`, scope, approvalRef); err != nil {
		return err
	}
	var approval string
	if err = tx.QueryRow(ctx, `SELECT approval_ref FROM app.history_live_validation_budget WHERE scope=$1 AND max_runs=3 AND max_sends=21 FOR UPDATE`, scope).Scan(&approval); err != nil {
		return err
	}
	if approval != approvalRef {
		return ErrConflict
	}
	var existing string
	err = tx.QueryRow(ctx, `SELECT run_id FROM app.history_live_validation_runs WHERE scope=$1 AND market=$2`, scope, a.Run.Market).Scan(&existing)
	if err == nil {
		if existing != a.RunID {
			return ErrBudget
		}
		return nil
	}
	if !errors.Is(err, pgx.ErrNoRows) {
		return err
	}
	if a.Run.ModelBudgetUsed != 0 {
		return ErrConflict
	}
	_, err = tx.Exec(ctx, `INSERT INTO app.history_live_validation_runs(run_id,scope,market) VALUES($1,$2,$3)`, a.RunID, scope, a.Run.Market)
	if err != nil {
		return err
	}
	if err = event(ctx, tx, a.RunID, "live_validation_run_reserved", map[string]any{"scope": scope, "max_runs": 3, "max_sends": 21}); err != nil {
		return err
	}
	return tx.Commit(ctx)
}
func reserveHistoryValidationSend(ctx context.Context, tx pgx.Tx, runID string) error {
	var scope string
	err := tx.QueryRow(ctx, `SELECT scope FROM app.history_live_validation_runs WHERE run_id=$1`, runID).Scan(&scope)
	if errors.Is(err, pgx.ErrNoRows) {
		return nil
	}
	if err != nil {
		return err
	}
	tag, err := tx.Exec(ctx, `UPDATE app.history_live_validation_budget SET sends_reserved=sends_reserved+1 WHERE scope=$1 AND sends_reserved<max_sends`, scope)
	if err != nil {
		return err
	}
	if tag.RowsAffected() != 1 {
		return ErrBudget
	}
	return nil
}

const Research28LiveValidationScope = "agent-a28-reader-live-20261026"
const Research28LiveApproval = "docs/evidence/agent-a28-reader-live-approved-20261026.json"

func (s *Store) ReserveResearch28ValidationRun(ctx context.Context, id, token string) error {
	return s.reserveHistoryValidationRun(ctx, id, token, Research28LiveValidationScope, Research28LiveApproval)
}

const Research28RecoveryLiveValidationScope = "agent-a28-reader-recovery-live-20261026"
const Research28RecoveryLiveApproval = "docs/evidence/agent-a28-reader-recovery-live-approved-20261026.json"

func (s *Store) ReserveResearch28RecoveryValidationRun(ctx context.Context, id, token string) error {
	return s.reserveHistoryValidationRun(ctx, id, token, Research28RecoveryLiveValidationScope, Research28RecoveryLiveApproval)
}

// Reading3 uses its own durable three-market ledger. Prior scopes remain immutable.
const Research28Reading3LiveValidationScope = "agent-a28-reading3-live-20261026"
const Research28Reading3LiveApproval = "docs/evidence/agent-a28-reading3-live-approved-20261026.json"

func (s *Store) ReserveResearch28Reading3ValidationRun(ctx context.Context, id, token string) error {
	return s.reserveHistoryValidationRun(ctx, id, token, Research28Reading3LiveValidationScope, Research28Reading3LiveApproval)
}
