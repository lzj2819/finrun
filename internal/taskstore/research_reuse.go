package taskstore

import (
	"context"

	"github.com/jackc/pgx/v5"
)

// MatchingResearch is a read-only hint. SubmitHistory repeats the lookup under
// the deployment admission lock so two tabs cannot race each other into the FIFO.
func (s *Store) MatchingResearch(ctx context.Context, owner, query string, pins VersionPins) (Run, error) {
	if !idPattern.MatchString(owner) || !idPattern.MatchString(query) {
		return Run{}, ErrInvalid
	}
	return s.matchResearch(ctx, s.pool, owner, HistoryRequest{QueryID: query, ReusePins: &pins})
}

func (s *Store) matchResearch(ctx context.Context, db interface {
	QueryRow(context.Context, string, ...any) pgx.Row
}, owner string, req HistoryRequest) (Run, error) {
	pins := req.ReusePins
	if pins == nil || pins.WorkflowVersion == "" || pins.PromptVersion == "" || pins.RuntimeVersion == "" {
		return Run{}, ErrInvalid
	}
	// A paused or interrupted run must pass the same version comparison
	// as resume. Older, incompatible checkpoints remain visible in history.
	// An unbound "latest" submission may fetch new data. Only coalesce it
	// while it is outstanding. A published result must match the exact input
	// (including security and mapping), model, mode, and prompt version.
	return scanRun(db.QueryRow(ctx, `SELECT `+runCols+` FROM app.runs r
        WHERE r.deployment=$1 AND r.owner_id=$2 AND r.input_contract=$3
        AND r.origin='manual' AND r.pipeline_kind='history_research'
        AND NOT (r.history_request ? 'investigation_input_ref')
        AND (
           ($4='' AND r.history_request->>'market'=$5 AND r.history_request->>'code'=$6
             AND NOT (r.history_request ? 'query_id') AND COALESCE((r.history_request->>'refresh')::boolean,false)=$7)
           OR ($4<>'' AND EXISTS (
              SELECT 1 FROM app.history_inputs h JOIN app.runs q ON q.id=h.run_id
              WHERE q.id=$4 AND q.owner_id=r.owner_id AND q.deployment=r.deployment
                AND q.status='succeeded' AND q.pipeline_kind='history_view'
                AND (r.history_request->>'query_id'=q.id OR EXISTS (
                    SELECT 1 FROM app.history_inputs k WHERE k.run_id=r.id
                      AND k.security_id=h.security_id AND k.input_hash=h.input_hash AND k.mapping_version=h.mapping_version))))
        )
        AND ((r.status IN ('queued','starting','running') AND r.recovery_block_reason='')
           OR (r.status IN ('paused','interrupted') AND r.recovery_block_reason='' AND r.version_pins=$13::jsonb)
           OR ($4<>'' AND NOT $8 AND r.status='succeeded' AND r.report_ref IS NOT NULL
               AND r.version_pins->>'workflow_version'=$9 AND r.version_pins->>'prompt_version'=$10
               AND r.version_pins->>'runtime_version'=$11 AND r.version_pins->>'model_name'=$12))
        ORDER BY (r.status='succeeded'),r.created_at DESC,r.id DESC LIMIT 1`,
		s.deployment, owner, HistoryContract, req.QueryID, req.Market, req.Code, req.Refresh, req.NewStudy,
		pins.WorkflowVersion, pins.PromptVersion, pins.RuntimeVersion, pins.ModelName, *pins))
}
