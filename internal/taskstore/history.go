package taskstore

import (
	"context"
	"encoding/json"
	"errors"
	"strings"
	"time"

	"finrun/internal/artifacts"
	"finrun/internal/history"
	"github.com/jackc/pgx/v5"
)

const HistoryContract = "history.1"

type HistoryRequest struct {
	Market  string `json:"market"`
	Code    string `json:"code"`
	Refresh bool   `json:"refresh,omitempty"`
	Version string `json:"version,omitempty"`
	QueryID string `json:"query_id,omitempty"`
	// InvestigationInputRef 只能由受控 Runtime 入口设置；公共提交结构没有此字段。
	InvestigationInputRef   *artifacts.Ref `json:"investigation_input_ref,omitempty"`
	InvestigationSourceMode string         `json:"-"`
}

// SubmitHistory shares the admission lock/FIFO budget with legacy tasks but
// uses a distinct request-key namespace. QueryID access is checked by runtime
// against owner-scoped frozen inputs before this call, and retained here.
func (s *Store) SubmitHistory(ctx context.Context, owner, key, kind string, request HistoryRequest) (Run, bool, error) {
	if !idPattern.MatchString(owner) || !idPattern.MatchString(key) || (kind != "history_view" && kind != "history_research") {
		return Run{}, false, ErrInvalid
	}
	code, err := history.Normalize(request.Market, request.Code)
	if err != nil {
		return Run{}, false, ErrInvalid
	}
	if request.Refresh && request.Version != "" || request.Version != "" && !hashPattern.MatchString(request.Version) || request.QueryID != "" && !idPattern.MatchString(request.QueryID) {
		return Run{}, false, ErrInvalid
	}
	if request.QueryID != "" && (kind != "history_research" || request.Refresh || request.Version != "") {
		return Run{}, false, ErrInvalid
	}
	if request.InvestigationInputRef != nil {
		ref := request.InvestigationInputRef
		if kind != "history_research" || request.Refresh || request.Version != "" || request.QueryID != "" ||
			!hashPattern.MatchString(ref.SHA256) || ref.Size <= 0 || (request.InvestigationSourceMode != "online" && request.InvestigationSourceMode != "sample") {
			return Run{}, false, ErrInvalid
		}
	} else if request.InvestigationSourceMode != "" {
		return Run{}, false, ErrInvalid
	}
	request.Code = code
	raw, err := json.Marshal(request)
	if err != nil {
		return Run{}, false, err
	}
	inputHash := digest(HistoryContract + "\x00" + kind + "\x00" + string(raw))
	hint := ""
	if request.Market == "CN" {
		parts := strings.Split(code, ".")
		code = parts[0]
		if len(parts) > 1 {
			hint = parts[1]
		}
	}
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return Run{}, false, err
	}
	defer tx.Rollback(ctx)
	if _, err = s.lockMeta(ctx, tx); err != nil {
		return Run{}, false, err
	}
	existing, err := scanRun(tx.QueryRow(ctx, `SELECT `+runCols+` FROM app.runs WHERE deployment=$1 AND owner_id=$2 AND input_contract=$3 AND request_key=$4`, s.deployment, owner, HistoryContract, key))
	if err == nil {
		var stored string
		if err = tx.QueryRow(ctx, `SELECT input_hash FROM app.runs WHERE id=$1`, existing.ID).Scan(&stored); err != nil {
			return Run{}, false, err
		}
		if stored != inputHash {
			return Run{}, false, ErrConflict
		}
		return existing, false, nil
	}
	if !errors.Is(err, ErrNotFound) {
		return Run{}, false, err
	}
	var count int
	if err = tx.QueryRow(ctx, `SELECT count(*) FROM app.runs WHERE deployment=$1 AND status='queued'`, s.deployment).Scan(&count); err != nil {
		return Run{}, false, err
	}
	if count >= QueueCapacity {
		return Run{}, false, ErrQueueFull
	}
	id, err := newID("h_")
	if err != nil {
		return Run{}, false, err
	}
	budget := BudgetFor(kind)
	sourceMode := "online"
	if request.InvestigationInputRef != nil {
		budget = BudgetFor("history_investigation")
		sourceMode = request.InvestigationSourceMode
	}
	_, err = tx.Exec(ctx, `INSERT INTO app.runs(id,deployment,owner_id,request_key,input_hash,company_code,source_mode,exchange_hint,status,input_contract,pipeline_kind,market,history_request,active_budget_us,model_budget_limit) VALUES($1,$2,$3,$4,$5,$6,$7,$8,'queued',$9,$10,$11,$12::jsonb,$13,$14)`, id, s.deployment, owner, key, inputHash, code, sourceMode, hint, HistoryContract, kind, request.Market, string(raw), budget.ActiveUS, budget.ModelSends)
	if err != nil {
		return Run{}, false, err
	}
	if err = event(ctx, tx, id, "queued", map[string]string{"source_mode": sourceMode, "input_contract": HistoryContract, "pipeline_kind": kind, "market": request.Market}); err != nil {
		return Run{}, false, err
	}
	run, err := scanRun(tx.QueryRow(ctx, `SELECT `+runCols+` FROM app.runs WHERE id=$1`, id))
	if err != nil {
		return Run{}, false, err
	}
	if err = tx.Commit(ctx); err != nil {
		return Run{}, false, err
	}
	return run, true, nil
}

func (s *Store) GetHistory(ctx context.Context, owner, id string) (Run, error) {
	return scanRun(s.pool.QueryRow(ctx, `SELECT `+runCols+` FROM app.runs WHERE deployment=$1 AND owner_id=$2 AND id=$3 AND input_contract=$4`, s.deployment, owner, id, HistoryContract))
}
func (s *Store) ListHistory(ctx context.Context, owner, kind string, limit int) ([]Run, error) {
	if kind != "history_view" && kind != "history_research" {
		return nil, ErrInvalid
	}
	if limit < 1 || limit > 100 {
		limit = 50
	}
	rows, err := s.pool.Query(ctx, `SELECT `+runCols+` FROM app.runs WHERE deployment=$1 AND owner_id=$2 AND input_contract=$3 AND pipeline_kind=$4 ORDER BY created_at DESC,id DESC LIMIT $5`, s.deployment, owner, HistoryContract, kind, limit)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	out := []Run{}
	for rows.Next() {
		run, err := scanRun(rows)
		if err != nil {
			return nil, err
		}
		out = append(out, run)
	}
	return out, rows.Err()
}

type HistoryInput struct {
	RunID          string    `json:"run_id"`
	SecurityID     string    `json:"security_id"`
	Market         string    `json:"market"`
	Code           string    `json:"code"`
	Exchange       string    `json:"exchange"`
	InputHash      string    `json:"input_hash"`
	ObservedAt     time.Time `json:"observed_at"`
	MappingVersion string    `json:"mapping_version"`
	ReceiptRef     string    `json:"receipt_ref"`
	ReceiptSize    int       `json:"receipt_size"`
	EnvelopeRef    string    `json:"envelope_ref"`
	EnvelopeSize   int       `json:"envelope_size"`
	CacheState     string    `json:"cache_state"`
}

const historyInputCols = `h.run_id,h.security_id,h.market,h.code,h.exchange,h.input_hash,h.observed_at,h.mapping_version,h.receipt_ref,h.receipt_size,h.envelope_ref,h.envelope_size,h.cache_state`

func scanHistoryInput(row pgx.Row) (HistoryInput, error) {
	var in HistoryInput
	err := row.Scan(&in.RunID, &in.SecurityID, &in.Market, &in.Code, &in.Exchange, &in.InputHash, &in.ObservedAt, &in.MappingVersion, &in.ReceiptRef, &in.ReceiptSize, &in.EnvelopeRef, &in.EnvelopeSize, &in.CacheState)
	if errors.Is(err, pgx.ErrNoRows) {
		err = ErrNotFound
	}
	return in, err
}

func (s *Store) FreezeHistoryInput(ctx context.Context, id, token string, in HistoryInput, snapshotRef, analysisRef string) error {
	if !hashPattern.MatchString(in.InputHash) || !hashPattern.MatchString(in.ReceiptRef) || !hashPattern.MatchString(in.EnvelopeRef) || !hashPattern.MatchString(snapshotRef) || in.SecurityID == "" || in.ObservedAt.IsZero() || (analysisRef != "" && !hashPattern.MatchString(analysisRef)) {
		return ErrInvalid
	}
	if in.CacheState != "network" && in.CacheState != "hit" && in.CacheState != "explicit_version" {
		return ErrInvalid
	}
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return err
	}
	defer tx.Rollback(ctx)
	a, err := s.authorized(ctx, tx, id, token)
	if err != nil {
		return err
	}
	if a.Run.InputContract != HistoryContract || a.Run.Market != in.Market || a.Run.CompanyCode != in.Code || (a.Run.ExchangeHint != "" && a.Run.ExchangeHint != in.Exchange) {
		return ErrConflict
	}
	if a.Run.ControlIntent != "" {
		return controlError(a.Run.ControlIntent)
	}
	if a.Run.SnapshotRef != "" {
		if a.Run.SnapshotRef == snapshotRef && a.Run.HistoryReceiptRef == in.ReceiptRef && a.Run.AnalysisRef == analysisRef {
			return nil
		}
		return ErrConflict
	}
	refs := []string{snapshotRef, in.ReceiptRef, in.EnvelopeRef}
	if analysisRef != "" {
		refs = append(refs, analysisRef)
	}
	for _, ref := range refs {
		var exists bool
		if err = tx.QueryRow(ctx, `SELECT EXISTS(SELECT 1 FROM app.artifacts WHERE run_id=$1 AND sha256=$2)`, a.RunID, ref).Scan(&exists); err != nil {
			return err
		}
		if !exists {
			return ErrConflict
		}
	}
	_, err = tx.Exec(ctx, `INSERT INTO app.history_inputs(run_id,security_id,market,code,exchange,input_hash,observed_at,mapping_version,receipt_ref,receipt_size,envelope_ref,envelope_size,cache_state) VALUES($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13)`, a.RunID, in.SecurityID, in.Market, in.Code, in.Exchange, in.InputHash, in.ObservedAt, in.MappingVersion, in.ReceiptRef, in.ReceiptSize, in.EnvelopeRef, in.EnvelopeSize, in.CacheState)
	if err != nil {
		return err
	}
	_, err = tx.Exec(ctx, `UPDATE app.runs SET snapshot_ref=$2,history_receipt_ref=$3,analysis_ref=$4,security_id=$5,updated_at=clock_timestamp() WHERE id=$1`, a.RunID, snapshotRef, in.ReceiptRef, analysisRef, in.SecurityID)
	if err != nil {
		return err
	}
	if err = event(ctx, tx, a.RunID, "history_frozen", map[string]string{"input_hash": in.InputHash, "snapshot_ref": snapshotRef, "market": in.Market, "code": in.Code, "cache_state": in.CacheState}); err != nil {
		return err
	}
	return tx.Commit(ctx)
}
func (s *Store) HistoryInput(ctx context.Context, owner, id string) (HistoryInput, error) {
	return scanHistoryInput(s.pool.QueryRow(ctx, `SELECT `+historyInputCols+` FROM app.history_inputs h JOIN app.runs r ON r.id=h.run_id WHERE r.deployment=$1 AND r.owner_id=$2 AND r.id=$3 AND r.input_contract=$4`, s.deployment, owner, id, HistoryContract))
}
func (s *Store) HistoryVersion(ctx context.Context, owner, market, code, version string) (HistoryInput, error) {
	code, err := history.Normalize(market, code)
	if err != nil || !hashPattern.MatchString(version) {
		return HistoryInput{}, ErrInvalid
	}
	hint := ""
	if market == "CN" {
		parts := strings.Split(code, ".")
		code = parts[0]
		if len(parts) > 1 {
			hint = parts[1]
		}
	}
	return scanHistoryInput(s.pool.QueryRow(ctx, `SELECT `+historyInputCols+` FROM app.history_inputs h JOIN app.runs r ON r.id=h.run_id WHERE r.deployment=$1 AND r.owner_id=$2 AND r.input_contract=$3 AND h.market=$4 AND h.code=$5 AND h.input_hash=$6 AND ($7='' OR h.exchange=$7) ORDER BY r.created_at DESC LIMIT 1`, s.deployment, owner, HistoryContract, market, code, version, hint))
}
func (s *Store) HistoryVersions(ctx context.Context, owner, market, code string) ([]HistoryInput, error) {
	code, err := history.Normalize(market, code)
	if err != nil {
		return nil, ErrInvalid
	}
	hint := ""
	if market == "CN" {
		parts := strings.Split(code, ".")
		code = parts[0]
		if len(parts) > 1 {
			hint = parts[1]
		}
	}
	rows, err := s.pool.Query(ctx, `SELECT DISTINCT ON (h.observed_at,h.input_hash) `+historyInputCols+` FROM app.history_inputs h JOIN app.runs r ON r.id=h.run_id WHERE r.deployment=$1 AND r.owner_id=$2 AND r.input_contract=$3 AND h.market=$4 AND h.code=$5 AND ($6='' OR h.exchange=$6) ORDER BY h.observed_at DESC,h.input_hash,r.created_at DESC LIMIT 50`, s.deployment, owner, HistoryContract, market, code, hint)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	out := []HistoryInput{}
	for rows.Next() {
		in, err := scanHistoryInput(rows)
		if err != nil {
			return nil, err
		}
		out = append(out, in)
	}
	return out, rows.Err()
}
