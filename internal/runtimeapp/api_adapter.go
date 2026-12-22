package runtimeapp

import (
	"context"
	"encoding/json"
	"errors"
	"finrun/internal/artifacts"
	"finrun/internal/taskapi"
	"finrun/internal/taskstore"
)

type apiStore struct {
	tasks *taskstore.Store
	files *artifacts.Store
}

func apiError(e error) error {
	switch {
	case errors.Is(e, taskstore.ErrNotFound):
		return taskapi.ErrNotFound
	case errors.Is(e, taskstore.ErrConflict):
		return taskapi.ErrConflict
	case errors.Is(e, taskstore.ErrQueueFull):
		return taskapi.ErrQueueFull
	case errors.Is(e, taskstore.ErrInvalid):
		return taskapi.ErrInvalidInput
	}
	return e
}
func apiRun(r taskstore.Run) taskapi.Run {
	caps := r.Capabilities()
	return taskapi.Run{RetryOf: r.RetryOf, ID: r.ID, Code: r.CompanyCode, ExchangeHint: r.ExchangeHint, SourceMode: r.SourceMode, Status: r.Status, DisplayStatus: caps.DisplayStatus, ControlIntent: r.ControlIntent, ControlRequestedAt: r.ControlRequestedAt, AllowedActions: caps.AllowedActions, Retryable: caps.Retryable, CreatedAt: r.CreatedAt, UpdatedAt: r.UpdatedAt, SnapshotRef: r.SnapshotRef, CandidateRef: r.CandidateRef, Epoch: r.Epoch, ActiveElapsedUS: r.ActiveElapsedUS, ModelBudgetUsed: r.ModelBudgetUsed, ModelBudgetLimit: r.ModelBudgetLimit, ReportRef: r.ReportRef, ReportQuality: r.ReportQuality}
}
func (s apiStore) Submit(c context.Context, o string, in taskapi.SubmitInput) (taskapi.Run, bool, error) {
	r, created, e := s.tasks.SubmitWithHint(c, o, in.RequestKey, in.Code, in.SourceMode, in.ExchangeHint)
	return apiRun(r), !created, apiError(e)
}
func (s apiStore) List(c context.Context, o string, limit int, before string) ([]taskapi.Run, error) {
	if before != "" {
		return nil, taskapi.ErrInvalidInput
	}
	rows, e := s.tasks.List(c, o, limit)
	out := []taskapi.Run{}
	for _, r := range rows {
		out = append(out, apiRun(r))
	}
	return out, apiError(e)
}
func (s apiStore) Get(c context.Context, o, id string) (taskapi.Run, error) {
	r, e := s.tasks.Get(c, o, id)
	if e == nil && r.InputContract != "legacy" {
		return taskapi.Run{}, taskapi.ErrNotFound
	}
	return apiRun(r), apiError(e)
}
func (s apiStore) Events(c context.Context, o, id string, after int64, limit int) ([]taskapi.Event, error) {
	if _, err := s.Get(c, o, id); err != nil {
		return nil, err
	}
	rows, e := s.tasks.Events(c, o, id, after, limit)
	out := []taskapi.Event{}
	for _, r := range rows {
		out = append(out, taskapi.Event{Seq: r.Seq, Kind: r.Kind, CreatedAt: r.CreatedAt, Payload: r.Payload})
	}
	return out, apiError(e)
}
func (s apiStore) Artifact(c context.Context, o, id, sha string) (taskapi.Artifact, error) {
	if _, err := s.Get(c, o, id); err != nil {
		return taskapi.Artifact{}, err
	}
	ref, e := s.tasks.Artifact(c, o, id, sha)
	if e != nil {
		return taskapi.Artifact{}, apiError(e)
	}
	raw, e := s.files.Get(artifacts.Ref{SHA256: ref.SHA256, Size: ref.Size})
	return taskapi.Artifact{ContentType: "application/json", Data: raw}, e
}
func (s apiStore) Report(c context.Context, owner, id, format string) (taskapi.Artifact, error) {
	report, e := s.tasks.GetReport(c, owner, id)
	if e != nil {
		return taskapi.Artifact{}, apiError(e)
	}
	ref := report.JSONRef
	if format == "markdown" {
		ref = report.MarkdownRef
	}
	data, e := s.Artifact(c, owner, id, ref)
	if e != nil {
		return taskapi.Artifact{}, e
	}
	if format == "markdown" {
		data.ContentType = "text/markdown"
		return data, nil
	}
	var body map[string]any
	if json.Unmarshal(data.Data, &body) != nil {
		return taskapi.Artifact{}, errors.New("report artifact invalid")
	}
	body["formal_report"] = true
	body["status"] = "published"
	body["published_at"] = report.PublishedAt
	data.Data, e = json.Marshal(body)
	return data, e
}
