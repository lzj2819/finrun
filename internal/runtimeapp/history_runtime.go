package runtimeapp

import (
	"context"
	"encoding/json"
	"errors"
	"time"

	"finrun/internal/artifacts"
	"finrun/internal/dataapi"
	"finrun/internal/history"
	"finrun/internal/snapshot"
	"finrun/internal/taskstore"
	"finrun/internal/worker"
)

type objectStorage interface {
	Put([]byte) (artifacts.Ref, error)
	Get(artifacts.Ref) ([]byte, error)
}

func (r *Runtime) objectStore(run taskstore.Run) objectStorage {
	if run.InputContract == taskstore.HistoryContract {
		return r.historyFiles
	}
	return r.files
}
func (r *Runtime) workersForRun(run taskstore.Run) *worker.Manager {
	if run.InputContract == taskstore.HistoryContract && r.historyWorkers != nil {
		return r.historyWorkers
	}
	return r.workers
}
func (r *Runtime) imageForRun(run taskstore.Run) string {
	if run.InputContract == taskstore.HistoryContract && r.cfg.HistoryWorkerImage != "" {
		return r.cfg.HistoryWorkerImage
	}
	return r.cfg.WorkerImage
}
func (r *Runtime) versionsForRun(run taskstore.Run) taskstore.VersionPins {
	if run.InputContract != taskstore.HistoryContract {
		return r.versions()
	}
	if run.Quick() {
		return taskstore.VersionPins{WorkerImage: r.imageForRun(run), ToolImage: r.imageForRun(run), InputContract: taskstore.HistoryContract, WorkflowVersion: "history-check.1.0", RuntimeVersion: "finrun-quick.1", MappingVersion: history.MappingSetVersion, AnalysisVersion: history.AnalysisVersion, RulesVersion: "history-demo.1.0"}
	}
	if run.PipelineKind == "history_view" {
		return taskstore.VersionPins{WorkerImage: r.imageForRun(run), InputContract: taskstore.HistoryContract, WorkflowVersion: "history-view.1.0", RuntimeVersion: "finrun-history-runtime.2", MappingVersion: history.MappingSetVersion}
	}
	if run.PipelineKind == "history_check" {
		return taskstore.VersionPins{WorkerImage: r.imageForRun(run), ToolImage: r.imageForRun(run), InputContract: taskstore.HistoryContract, WorkflowVersion: "history-check.1.0", AnalysisVersion: "history-analysis.1.0", MappingVersion: history.MappingSetVersion, RulesVersion: "history-demo.1.0", RuntimeVersion: "finrun-history-runtime.2"}
	}
	pins := taskstore.VersionPins{WorkerImage: r.imageForRun(run), ToolImage: r.imageForRun(run), InputContract: taskstore.HistoryContract, AnalysisVersion: "history-analysis.1.0", MappingVersion: history.MappingSetVersion, WorkflowVersion: "finrun-history-agent.1.0", PromptVersion: "history-claims.1.0", RulesVersion: "history-demo.1.0", RuntimeVersion: "finrun-history-runtime.2-" + r.modelMode(), ModelName: r.cfg.ModelName}
	if investigationRun(run) {
		pins.WorkflowVersion, pins.PromptVersion = investigationWorkflow, investigationPrompt
		pins.RuntimeVersion = "finrun-investigation-runtime.1.0-" + r.modelMode()
		return pins
	}
	// Existing pins select their own workflow even when the admission flag changes.
	if run.VersionPins.WorkflowVersion == researchWorkflow || (run.VersionPins.WorkflowVersion == "" && r.cfg.ResearchV2Enabled) {
		pins.WorkflowVersion, pins.PromptVersion = researchWorkflow, researchPrompt
		pins.RuntimeVersion = "finrun-research-runtime.2-" + r.modelMode()
	}
	if run.VersionPins.WorkflowVersion == research21Workflow || (run.VersionPins.WorkflowVersion == "" && r.cfg.ResearchV21Enabled) {
		pins.WorkflowVersion, pins.PromptVersion = research21Workflow, research21Prompt
		pins.RuntimeVersion = "finrun-research-runtime.2.1-" + r.modelMode()
	}
	if run.VersionPins.WorkflowVersion == research22Workflow || (run.VersionPins.WorkflowVersion == "" && r.cfg.ResearchV22Enabled) {
		pins.WorkflowVersion, pins.PromptVersion = research22Workflow, research22Prompt
		pins.RuntimeVersion = "finrun-research-runtime.2.2-" + r.modelMode()
	}
	if run.VersionPins.WorkflowVersion == research23Workflow || (run.VersionPins.WorkflowVersion == "" && r.cfg.ResearchV23Enabled) {
		pins.WorkflowVersion, pins.PromptVersion = research23Workflow, research23Prompt
		pins.RuntimeVersion = "finrun-research-runtime.2.3-" + r.modelMode()
	}
	if run.VersionPins.WorkflowVersion == research24Workflow || (run.VersionPins.WorkflowVersion == "" && r.cfg.ResearchV24Enabled) {
		pins.WorkflowVersion, pins.PromptVersion = research24Workflow, research24Prompt
		pins.RuntimeVersion = "finrun-research-runtime.2.4-" + r.modelMode()
	}
	if run.VersionPins.WorkflowVersion == research25Workflow || (run.VersionPins.WorkflowVersion == "" && r.cfg.ResearchV25Enabled) {
		pins.WorkflowVersion, pins.PromptVersion = research25Workflow, research25Prompt
		pins.RuntimeVersion = "finrun-research-runtime.2.5-" + r.modelMode()
	}
	if run.VersionPins.WorkflowVersion == research26Workflow || (run.VersionPins.WorkflowVersion == "" && r.cfg.ResearchV26Enabled) {
		pins.WorkflowVersion, pins.PromptVersion = research26Workflow, research26Prompt
		pins.RuntimeVersion = "finrun-research-runtime.2.6-" + r.modelMode()
	}
	if run.VersionPins.WorkflowVersion == research27Workflow || (run.VersionPins.WorkflowVersion == "" && r.cfg.ResearchV27Enabled) {
		pins.WorkflowVersion, pins.PromptVersion = research27Workflow, research27Prompt
		pins.RuntimeVersion = "finrun-research-runtime.2.7-" + r.modelMode()
	}
	if run.VersionPins.WorkflowVersion == research28Workflow || (run.VersionPins.WorkflowVersion == "" && r.cfg.ResearchV28Enabled) {
		pins.WorkflowVersion, pins.PromptVersion = research28Workflow, research28Prompt
		pins.RuntimeVersion = "finrun-research-runtime.2.8-" + r.modelMode()
	}
	return pins
}
func (r *Runtime) fetchHistory(x *activeAttempt, a taskstore.Attempt) (any, error) {
	if !r.cfg.HistoryEnabled {
		return nil, codedFailure("HISTORY_DISABLED")
	}
	if a.Run.SnapshotRef != "" {
		return map[string]string{"snapshot_id": a.RunID, "snapshot_hash": a.Run.SnapshotRef}, nil
	}
	var request taskstore.HistoryRequest
	if err := json.Unmarshal(a.Run.HistoryRequest, &request); err != nil {
		return nil, err
	}
	if a.Run.Origin == "monitor" && a.Run.FrozenInputRef != "" {
		frozen, err := r.historyFiles.FreezeInherited(a.Run.OwnerID, a.RunID, artifacts.Ref{SHA256: a.Run.FrozenInputRef, Size: a.Run.FrozenInputSize})
		if err != nil {
			return nil, err
		}
		return r.bindHistory(x.ctx, a, frozen, "explicit_version")
	}
	if request.Version != "" || request.QueryID != "" {
		var input taskstore.HistoryInput
		var err error
		if request.QueryID != "" {
			input, err = r.tasks.HistoryInput(x.ctx, a.Run.OwnerID, request.QueryID)
		} else {
			input, err = r.tasks.HistoryVersion(x.ctx, a.Run.OwnerID, request.Market, request.Code, request.Version)
		}
		if err != nil {
			return nil, err
		}
		if a.Run.PipelineKind == "history_research" || a.Run.Observation() {
			parentRaw, err := r.historyFiles.Get(artifacts.Ref{SHA256: input.ReceiptRef, Size: input.ReceiptSize})
			if err != nil {
				return nil, err
			}
			var parent artifacts.FrozenHistory
			if json.Unmarshal(parentRaw, &parent) != nil || parent.OwnerID != a.Run.OwnerID {
				return nil, taskstore.ErrConflict
			}
			if parent.AnalysisEnvelope == nil {
				return r.enrichHistory(x, a, input, parent)
			}
		}
		frozen, err := r.historyFiles.FreezeInherited(a.Run.OwnerID, a.RunID, artifacts.Ref{SHA256: input.ReceiptRef, Size: input.ReceiptSize})
		if err != nil {
			return nil, err
		}
		return r.bindHistory(x.ctx, a, frozen, "explicit_version")
	}
	client, err := dataapi.New(r.cfg.DataURL, r.cfg.DataToken)
	if err != nil {
		return nil, err
	}
	if err = client.Connect(x.ctx); err != nil {
		return nil, err
	}
	physical := "history_" + a.ID
	hash := snapshot.Digest(a.Run.HistoryRequest)
	op, created, err := r.beginOperation(x, a, "fetch_history", physical, "data", hash)
	if err != nil {
		return nil, err
	}
	if !created {
		return nil, errors.New("history source operation is not safely repeatable")
	}
	if err = r.tasks.BindOperationInstance(x.ctx, a.ID, a.Token, op.ID, client.InstanceID()); err != nil {
		return nil, err
	}
	input := dataapi.HistoryInput{Market: request.Market, Code: request.Code, Refresh: request.Refresh}
	begin, get, cancelSource := client.BeginHistory, client.GetHistory, client.CancelHistory
	if a.Run.PipelineKind == "history_research" || a.Run.Observation() {
		begin, get, cancelSource = client.BeginHistoryAnalysis, client.GetHistoryAnalysis, client.CancelHistoryAnalysis
	}
	view, err := begin(x.ctx, physical, input, 120)
	var rejected *dataapi.ServiceError
	if errors.As(err, &rejected) && rejected.MonitorNotDispatched(client.InstanceID()) {
		cleanup, done := context.WithTimeout(context.Background(), 5*time.Second)
		defer done()
		raw, _ := json.Marshal(map[string]any{"code": rejected.Code, "http_status": rejected.Status, "instance_id": rejected.InstanceID, "execution_dispatched": false})
		ref, e := r.save(cleanup, a, raw, "history_admission_rejected")
		if e != nil {
			return nil, e
		}
		if e = r.tasks.FailOperation(cleanup, a.ID, a.Token, op.ID, ref.SHA256, true); e != nil {
			return nil, e
		}
		return nil, err
	}
	for err == nil && !dataapi.Terminal(view) {
		select {
		case <-x.ctx.Done():
			err = x.ctx.Err()
		case <-time.After(150 * time.Millisecond):
			view, err = get(x.ctx, physical, input)
		}
	}
	cleanup, done := context.WithTimeout(context.Background(), 25*time.Second)
	defer done()
	if err != nil {
		stopped, stopErr := cancelSource(cleanup, physical, input)
		for stopErr == nil && !dataapi.Terminal(stopped) {
			select {
			case <-cleanup.Done():
				stopErr = cleanup.Err()
			case <-time.After(150 * time.Millisecond):
				stopped, stopErr = get(cleanup, physical, input)
			}
		}
		var ref artifacts.Ref
		if len(stopped.Raw) > 0 {
			ref, _ = r.save(cleanup, a, stopped.Raw, "history_source_stop")
		}
		_ = r.tasks.FailOperation(cleanup, a.ID, a.Token, op.ID, ref.SHA256, stopErr == nil && dataapi.Terminal(stopped))
		if stopErr == nil && dataapi.Terminal(stopped) && ref.SHA256 != "" && r.rememberReceipt(cleanup, a, op.ID, stopped, ref) == nil {
			_ = r.deliverReceipt(cleanup, client, op.ID, stopped)
		}
		return nil, err
	}
	responseRef, err := r.save(cleanup, a, view.Raw, "history_source_terminal")
	if err != nil {
		return nil, err
	}
	if err = r.rememberReceipt(cleanup, a, op.ID, view, responseRef); err != nil {
		return nil, err
	}
	if view.Status != "completed" {
		_ = r.tasks.FailOperation(cleanup, a.ID, a.Token, op.ID, responseRef.SHA256, true)
		_ = r.deliverReceipt(cleanup, client, op.ID, view)
		var failure struct {
			Code string `json:"code"`
		}
		if json.Unmarshal(view.Error, &failure) == nil && stableFailure.MatchString(failure.Code) {
			return nil, codedFailure(failure.Code)
		}
		return nil, codedFailure("HISTORY_SOURCE_FAILED")
	}
	freeze := r.historyFiles.FreezeHistoryOperation
	if a.Run.PipelineKind == "history_research" || a.Run.Observation() {
		freeze = r.historyFiles.FreezeAnalysisOperation
	}
	frozen, err := freeze(a.Run.OwnerID, a.RunID, view.Raw)
	if err != nil {
		_ = r.tasks.FailOperation(cleanup, a.ID, a.Token, op.ID, responseRef.SHA256, true)
		_ = r.deliverReceipt(cleanup, client, op.ID, view)
		return nil, err
	}
	var cache struct {
		Cache struct {
			State string `json:"state"`
		} `json:"cache"`
	}
	if err = json.Unmarshal(view.Result, &cache); err != nil {
		return nil, err
	}
	result, err := r.bindHistory(cleanup, a, frozen, cache.Cache.State)
	if err != nil {
		_ = r.tasks.FailOperation(cleanup, a.ID, a.Token, op.ID, responseRef.SHA256, true)
		_ = r.deliverReceipt(cleanup, client, op.ID, view)
		return nil, err
	}
	if err = r.completeExitedOperation(cleanup, a, op.ID, frozen.Dataset.SHA256); err != nil {
		if errors.Is(err, taskstore.ErrControl) {
			_ = r.deliverReceipt(cleanup, client, op.ID, view)
		}
		return nil, err
	}
	if err = r.deliverReceipt(cleanup, client, op.ID, view); err != nil {
		return nil, err
	}
	return result, nil
}

func (r *Runtime) bindHistory(ctx context.Context, a taskstore.Attempt, f artifacts.FrozenHistory, cacheState string) (any, error) {
	refs := []artifacts.Ref{f.Dataset, f.Envelope, f.Receipt}
	for _, ref := range f.RawResponses {
		refs = append(refs, ref)
	}
	if f.SourceOperation != nil {
		refs = append(refs, f.SourceOperation.Evidence)
	}
	if f.AnalysisEnvelope != nil {
		refs = append(refs, *f.AnalysisEnvelope)
	}
	if f.AnalysisMetadata != nil {
		refs = append(refs, *f.AnalysisMetadata)
	}
	entries := []taskstore.Artifact{}
	for _, ref := range refs {
		entries = append(entries, taskstore.Artifact{SHA256: ref.SHA256, Size: ref.Size, Kind: "history_source_evidence"})
	}
	if err := r.tasks.RegisterArtifacts(ctx, a.ID, a.Token, entries); err != nil {
		return nil, err
	}
	snapshotRef := f.Dataset.SHA256
	eligibility := ""
	if a.Run.PipelineKind == "history_research" || a.Run.Observation() {
		if f.AnalysisEnvelope == nil {
			return nil, codedFailure("HISTORY_ELIGIBILITY_UNCONFIRMED")
		}
		raw, err := r.historyFiles.Get(*f.AnalysisEnvelope)
		if err != nil {
			return nil, err
		}
		analysis, err := history.ValidateAnalysis(raw)
		if err != nil {
			return nil, err
		}
		plan, err := history.BuildAnalysis(analysis)
		if err != nil {
			return nil, err
		}
		objRaw, err := json.Marshal(plan)
		if err != nil {
			return nil, err
		}
		obj, err := snapshot.DecodeObject(objRaw)
		if err != nil {
			return nil, err
		}
		canonical, err := history.Canonical(obj)
		if err != nil {
			return nil, err
		}
		ref, err := r.save(ctx, a, canonical, "history_analysis_input")
		if err != nil {
			return nil, err
		}
		snapshotRef = ref.SHA256
		eligibility = analysis.Metadata.Eligibility.State
	}
	observed, err := time.Parse(time.RFC3339Nano, f.ObservedAt)
	if err != nil {
		return nil, err
	}
	security := f.Company.Market + ":" + f.Company.Code + ":" + f.Company.Exchange + ":" + f.Company.SourceID
	input := taskstore.HistoryInput{SecurityID: security, Market: f.Company.Market, Code: f.Company.Code, Exchange: f.Company.Exchange, InputHash: f.InputHash, ObservedAt: observed, MappingVersion: f.MappingVersion, ReceiptRef: f.Receipt.SHA256, ReceiptSize: f.Receipt.Size, EnvelopeRef: f.Envelope.SHA256, EnvelopeSize: f.Envelope.Size, CacheState: cacheState}
	analysisRef := ""
	if f.AnalysisEnvelope != nil {
		analysisRef = f.AnalysisEnvelope.SHA256
	}
	if err = r.tasks.FreezeHistoryInput(ctx, a.ID, a.Token, input, snapshotRef, analysisRef); err != nil {
		return nil, err
	}
	if a.Run.PipelineKind == "history_research" && eligibility != "nonfinancial" {
		if eligibility == "financial" {
			return nil, codedFailure("HISTORY_FINANCIAL_DISPLAY_ONLY")
		}
		return nil, codedFailure("HISTORY_ELIGIBILITY_UNCONFIRMED")
	}
	return map[string]string{"snapshot_id": a.RunID, "snapshot_hash": snapshotRef}, nil
}

func (r *Runtime) historyEnvelope(ctx context.Context, owner, id string) (*history.Envelope, taskstore.HistoryInput, error) {
	in, err := r.tasks.HistoryInput(ctx, owner, id)
	if err != nil {
		return nil, in, err
	}
	raw, err := r.historyFiles.Get(artifacts.Ref{SHA256: in.EnvelopeRef, Size: in.EnvelopeSize})
	if err != nil {
		return nil, in, err
	}
	env, err := history.Validate(raw)
	return env, in, err
}

func (r *Runtime) reconcileHistoryData(ctx context.Context, a taskstore.Attempt, op taskstore.Operation) error {
	if op.ServiceInstanceID == "" {
		// Instance binding is durably committed before the first HTTP POST.
		// An unbound fresh intent therefore never crossed the dispatch boundary.
		return r.tasks.ReconcileOperation(ctx, a.ID, op.ID, "")
	}
	client, err := dataapi.New(r.cfg.DataURL, r.cfg.DataToken)
	if err != nil {
		return err
	}
	if err = client.Connect(ctx); err != nil {
		return err
	}
	if client.InstanceID() != op.ServiceInstanceID {
		return errors.New("history service instance exit UNKNOWN; slot retained")
	}
	var request taskstore.HistoryRequest
	if err = json.Unmarshal(a.Run.HistoryRequest, &request); err != nil {
		return err
	}
	input := dataapi.HistoryInput{Market: request.Market, Code: request.Code, Refresh: request.Refresh}
	get, cancelSource := client.GetHistory, client.CancelHistory
	if a.Run.PipelineKind == "history_research" || a.Run.Observation() {
		get, cancelSource = client.GetHistoryAnalysis, client.CancelHistoryAnalysis
	}
	view, err := cancelSource(ctx, op.PhysicalID, input)
	if err != nil {
		return err
	}
	for !dataapi.Terminal(view) {
		select {
		case <-ctx.Done():
			return ctx.Err()
		case <-time.After(150 * time.Millisecond):
			view, err = get(ctx, op.PhysicalID, input)
			if err != nil {
				return err
			}
		}
	}
	ref, err := r.historyFiles.Put(view.Raw)
	if err != nil {
		return err
	}
	if err = r.rememberReceipt(ctx, a, op.ID, view, ref); err != nil {
		return err
	}
	if err = r.tasks.ReconcileOperation(ctx, a.ID, op.ID, ""); err != nil {
		return err
	}
	return r.deliverReceipt(ctx, client, op.ID, view)
}
