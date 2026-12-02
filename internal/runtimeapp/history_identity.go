package runtimeapp

import (
	"context"
	"encoding/json"
	"errors"
	"finrun/internal/artifacts"
	"finrun/internal/dataapi"
	"finrun/internal/history"
	"finrun/internal/snapshot"
	"finrun/internal/taskstore"
	"math"
	"time"
)

func identityInput(e *history.Envelope) dataapi.HistoryIdentityInput {
	rawBytes := 0
	for _, r := range e.RawResponses {
		rawBytes += r.Bytes
	}
	remaining := 0
	observed, err := time.Parse(time.RFC3339Nano, e.Dataset.ObservedAt)
	latest := observed
	valid := err == nil
	if records, ok := e.Object["raw_responses"].([]any); ok {
		for _, v := range records {
			record, ok := v.(map[string]any)
			if !ok {
				valid = false
				break
			}
			end, err := time.Parse(time.RFC3339Nano, str(record, "finished_at"))
			if err != nil {
				valid = false
				break
			}
			if end.After(latest) {
				latest = end
			}
		}
	} else {
		valid = false
	}
	if valid {
		remaining = 120 - int(math.Ceil(latest.Sub(observed).Seconds()))
	}
	return dataapi.HistoryIdentityInput{Market: e.Dataset.Company.Market, Code: e.Dataset.Company.Code, SourceID: e.Dataset.Company.SourceID, HistoryHash: e.InputHash, PreviousRequests: e.RequestCount, PreviousRawBytes: rawBytes, RemainingSeconds: remaining}
}
func (r *Runtime) enrichHistory(x *activeAttempt, a taskstore.Attempt, in taskstore.HistoryInput, parent artifacts.FrozenHistory) (any, error) {
	env, _, err := r.historyEnvelope(x.ctx, a.Run.OwnerID, in.RunID)
	if err != nil {
		return nil, err
	}
	input := identityInput(env)
	parentRef := artifacts.Ref{SHA256: in.ReceiptRef, Size: in.ReceiptSize}
	if input.Market == "CN" {
		identityRaw, _ := history.Canonical(map[string]any{"schema_version": "history-identity-response.1.0", "history_input_hash": env.InputHash, "market": input.Market, "code": input.Code, "source_company_id": input.SourceID, "observed_at": time.Now().UTC().Format(time.RFC3339Nano), "raw_responses": []any{}, "request_count": 0})
		analysisRaw, err := history.ComposeAnalysis(env, identityRaw)
		if err != nil {
			return nil, err
		}
		f, err := r.historyFiles.FreezeComposedAnalysis(a.Run.OwnerID, a.RunID, analysisRaw, parentRef, nil)
		if err != nil {
			return nil, err
		}
		return r.bindHistory(x.ctx, a, f, "explicit_version")
	}
	client, err := dataapi.New(r.cfg.DataURL, r.cfg.DataToken)
	if err != nil {
		return nil, err
	}
	if err = client.Connect(x.ctx); err != nil {
		return nil, err
	}
	requestRaw, _ := json.Marshal(input)
	physical := "identity_" + a.ID
	op, created, err := r.beginOperation(x, a, "history_identity", physical, "data", snapshot.Digest(requestRaw))
	if err != nil {
		return nil, err
	}
	if !created {
		return nil, errors.New("identity operation not repeatable")
	}
	if err = r.tasks.BindOperationInstance(x.ctx, a.ID, a.Token, op.ID, client.InstanceID()); err != nil {
		return nil, err
	}
	view, err := client.BeginHistoryIdentity(x.ctx, physical, input)
	var rejected *dataapi.ServiceError
	if errors.As(err, &rejected) && rejected.MonitorNotDispatched(client.InstanceID()) {
		c, done := context.WithTimeout(context.Background(), 5*time.Second)
		defer done()
		raw, _ := json.Marshal(map[string]any{"code": rejected.Code, "instance_id": rejected.InstanceID, "execution_dispatched": false})
		ref, saveErr := r.save(c, a, raw, "history_identity_rejected")
		if saveErr != nil {
			return nil, saveErr
		}
		if e := r.tasks.FailOperation(c, a.ID, a.Token, op.ID, ref.SHA256, true); e != nil {
			return nil, e
		}
		return nil, err
	}
	for err == nil && !dataapi.Terminal(view) {
		select {
		case <-x.ctx.Done():
			err = x.ctx.Err()
		case <-time.After(150 * time.Millisecond):
			view, err = client.GetHistoryIdentity(x.ctx, physical, input)
		}
	}
	c, done := context.WithTimeout(context.Background(), 25*time.Second)
	defer done()
	failed := err != nil
	if err != nil {
		view, err = client.CancelHistoryIdentity(c, physical, input)
		for err == nil && !dataapi.Terminal(view) {
			select {
			case <-c.Done():
				err = c.Err()
			case <-time.After(150 * time.Millisecond):
				view, err = client.GetHistoryIdentity(c, physical, input)
			}
		}
		if err != nil {
			return nil, err
		}
	}
	ref, err := r.save(c, a, view.Raw, "history_identity_terminal")
	if err != nil {
		return nil, err
	}
	if err = r.rememberReceipt(c, a, op.ID, view, ref); err != nil {
		return nil, err
	}
	finishFailure := func(cause error) (any, error) {
		if err := r.tasks.FailOperation(c, a.ID, a.Token, op.ID, ref.SHA256, true); err != nil {
			return nil, err
		}
		_ = r.deliverReceipt(c, client, op.ID, view)
		return nil, cause
	}
	if failed || view.Status != "completed" {
		return finishFailure(codedFailure("HISTORY_IDENTITY_FAILED"))
	}
	analysisRaw, err := history.ComposeAnalysis(env, view.Result)
	if err != nil {
		return finishFailure(err)
	}
	frozen, err := r.historyFiles.FreezeComposedAnalysis(a.Run.OwnerID, a.RunID, analysisRaw, parentRef, view.Raw)
	if err != nil {
		return finishFailure(err)
	}
	result, err := r.bindHistory(c, a, frozen, "explicit_version")
	if err != nil {
		return finishFailure(err)
	}
	if err = r.completeExitedOperation(c, a, op.ID, frozen.Dataset.SHA256); err != nil {
		_ = r.deliverReceipt(c, client, op.ID, view)
		return nil, err
	}
	if err = r.deliverReceipt(c, client, op.ID, view); err != nil {
		return nil, err
	}
	return result, nil
}
