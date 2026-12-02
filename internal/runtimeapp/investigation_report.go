package runtimeapp

import (
	"archive/zip"
	"bytes"
	"context"
	"encoding/json"
	"time"

	"finrun/internal/artifacts"
	"finrun/internal/snapshot"
	"finrun/internal/taskapi"
	"finrun/internal/taskstore"
)

func validInvestigationContent(body map[string]any, run taskstore.Run) bool {
	if !boundInvestigationReport(body, run) {
		return false
	}
	projection := map[string]any{}
	for key, value := range body {
		if key != "content_hash" {
			projection[key] = value
		}
	}
	hash, err := agentHash(projection)
	return err == nil && hash == str(body, "content_hash")
}

func (s controlStore) investigationReportArtifact(ctx context.Context, owner string, run taskstore.Run, report taskstore.Report, format string, raw []byte) (taskapi.Artifact, error) {
	if format == "markdown" {
		parentRef, err := s.tasks.Artifact(ctx, owner, run.ID, report.JSONRef)
		if err != nil {
			return taskapi.Artifact{}, apiError(err)
		}
		parentRaw, err := s.runtime.historyFiles.Get(artifacts.Ref{SHA256: report.JSONRef, Size: parentRef.Size})
		if err != nil {
			return taskapi.Artifact{}, err
		}
		parent, err := snapshot.DecodeObject(parentRaw)
		if err != nil || !validInvestigationContent(parent, run) {
			return taskapi.Artifact{}, taskapi.ErrInvalidInput
		}
		return taskapi.Artifact{ContentType: "text/markdown; charset=utf-8", Data: raw}, nil
	}
	body, err := snapshot.DecodeObject(raw)
	if err != nil || !validInvestigationContent(body, run) {
		return taskapi.Artifact{}, taskapi.ErrInvalidInput
	}
	if format == "bundle" {
		mdRef, err := s.tasks.Artifact(ctx, owner, run.ID, report.MarkdownRef)
		if err != nil {
			return taskapi.Artifact{}, apiError(err)
		}
		markdown, err := s.runtime.historyFiles.Get(artifacts.Ref{SHA256: report.MarkdownRef, Size: mdRef.Size})
		if err != nil {
			return taskapi.Artifact{}, err
		}
		var out bytes.Buffer
		writer := zip.NewWriter(&out)
		for name, content := range map[string][]byte{"report.json": raw, "report.md": markdown} {
			header := &zip.FileHeader{Name: name, Method: zip.Store}
			header.SetModTime(time.Date(1980, 1, 1, 0, 0, 0, 0, time.UTC))
			file, err := writer.CreateHeader(header)
			if err != nil {
				return taskapi.Artifact{}, err
			}
			if _, err = file.Write(content); err != nil {
				return taskapi.Artifact{}, err
			}
		}
		if err = writer.Close(); err != nil {
			return taskapi.Artifact{}, err
		}
		return taskapi.Artifact{ContentType: "application/zip", Data: out.Bytes()}, nil
	}
	body["investigation_status"] = body["status"]
	body["formal_report"] = true
	body["status"] = "published"
	body["published_at"] = report.PublishedAt
	encoded, err := json.Marshal(body)
	return taskapi.Artifact{ContentType: "application/json", Data: encoded}, err
}
