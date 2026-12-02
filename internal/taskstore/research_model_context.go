package taskstore

import (
	"context"
	"regexp"

	"github.com/jackc/pgx/v5"
)

// BindResearchModelContext freezes dispatch parents before reserving a model send.
// A pause/crash may leave a binding without an operation; it cannot replace it.
// Era 3.1 (ADR-0033): interpreter steps bind through the same mechanism.
func (s *Store) BindResearchModelContext(ctx context.Context, id, token, key, inputHash, ref string) error {
	if !regexp.MustCompile(`^r_(reviewer_[1-3]|interpreter_[12])$`).MatchString(key) || !hashPattern.MatchString(inputHash) {
		return ErrInvalid
	}
	return s.writeAttempt(ctx, id, token, func(tx pgx.Tx, a Attempt) error {
		if a.Run.PipelineKind != "history_research" || (a.Run.VersionPins.WorkflowVersion != "finrun-research-agent.2.7" && a.Run.VersionPins.WorkflowVersion != "finrun-research-agent.2.8") {
			return ErrInvalid
		}
		if err := checkArtifact(ctx, tx, a.RunID, ref); err != nil {
			return err
		}
		if _, err := tx.Exec(ctx, `INSERT INTO app.research_model_contexts(run_id,model_step,input_hash,context_ref,created_by_attempt) VALUES($1,$2,$3,$4,$5) ON CONFLICT(run_id,model_step) DO NOTHING`, a.RunID, key, inputHash, ref, id); err != nil {
			return err
		}
		var storedHash, storedRef string
		if err := tx.QueryRow(ctx, `SELECT input_hash,context_ref FROM app.research_model_contexts WHERE run_id=$1 AND model_step=$2`, a.RunID, key).Scan(&storedHash, &storedRef); err != nil {
			return err
		}
		if storedHash != inputHash || storedRef != ref {
			return ErrConflict
		}
		return nil
	})
}
