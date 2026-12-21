package runtimeapp

import (
	"context"
	"encoding/json"
	"errors"
	"os"
	"path/filepath"
	"time"

	"finrun/internal/artifacts"
	"finrun/internal/history"
	"finrun/internal/snapshot"
	"finrun/internal/taskapi"
	"finrun/internal/taskstore"
)

const preparationRequestVersion = "finrun-cninfo-preparation.1"
const preparationStatusVersion = "finrun-cninfo-preparation-status.1"

type investigationPreparation struct {
	SchemaVersion string `json:"schema_version"`
	SnapshotHash  string `json:"parent_snapshot_sha256"`
	ReportHash    string `json:"parent_report_sha256"`
	AnalysisHash  string `json:"analysis_sha256"`
	PublishedAt   string `json:"published_at"`
}

func (p investigationPreparation) key() string {
	return p.SnapshotHash + "-" + p.ReportHash
}

func (s controlStore) preparationFor(run taskstore.Run) (string, investigationPreparation, bool) {
	dir := s.runtime.cfg.InvestigationPreparationDir
	if dir == "" || s.runtime.cfg.InvestigationEvidenceDir == "" || run.Market != "CN" || run.SourceMode != "online" ||
		!investigationDigest.MatchString(run.SnapshotRef) || !investigationDigest.MatchString(run.ReportRef) ||
		!investigationDigest.MatchString(run.AnalysisRef) {
		return "", investigationPreparation{}, false
	}
	return dir, investigationPreparation{
		SchemaVersion: preparationRequestVersion, SnapshotHash: run.SnapshotRef,
		ReportHash: run.ReportRef, AnalysisHash: run.AnalysisRef,
	}, true
}

func preparationAvailability(dir string, request investigationPreparation, out taskapi.InvestigationAvailability) taskapi.InvestigationAvailability {
	base := filepath.Join(dir, request.key())
	statusPath := base + ".status.json"
	info, err := os.Lstat(statusPath)
	if err == nil && info.Mode().IsRegular() && info.Size() > 0 && info.Size() <= 4096 {
		raw, err := os.ReadFile(statusPath)
		status, parseErr := snapshot.DecodeObject(raw)
		if err == nil && parseErr == nil && str(status, "schema_version") == preparationStatusVersion &&
			str(status, "parent_snapshot_sha256") == request.SnapshotHash &&
			str(status, "parent_report_sha256") == request.ReportHash && str(status, "analysis_sha256") == request.AnalysisHash {
			switch str(status, "status") {
			case "preparing":
				out.Status, out.Reason = "preparing", ""
				return out
			case "ready":
				// The authoritative check is a compatible registered pack.
				return out
			case "unavailable":
				out.Reason = "evidence_preparation_failed"
				switch str(status, "reason") {
				case "filing_revision_unconfirmed":
					out.Reason = "evidence_version_unconfirmed"
				case "filing_issuer_mismatch":
					out.Reason = "evidence_identity_mismatch"
				case "filing_period_mismatch":
					out.Reason = "evidence_period_mismatch"
				case "filing_download_unavailable", "filing_metadata_unavailable":
					out.Reason = "evidence_source_unavailable"
				case "filing_metadata_incompatible", "filing_url_incompatible", "filing_pdf_hash_mismatch":
					out.Reason = "evidence_unverified"
				}
				return out
			}
		}
	}
	info, err = os.Lstat(base + ".request.json")
	if err == nil && info.Mode().IsRegular() {
		out.Status, out.Reason = "preparing", ""
		return out
	}
	if errors.Is(err, os.ErrNotExist) {
		// A non-existent mount should not present an action which always fails.
		if parent, statErr := os.Stat(dir); statErr == nil && parent.IsDir() {
			out.CanPrepare = true
		}
	}
	return out
}

func (s controlStore) PrepareInvestigation(ctx context.Context, owner, id string) (taskapi.InvestigationAvailability, error) {
	run, err := s.researchRun(ctx, owner, id)
	if err != nil {
		return taskapi.InvestigationAvailability{}, err
	}
	out, _, err := s.prepareReportInvestigation(ctx, run)
	if err != nil || out.Reason != "evidence_unavailable" {
		return out, err
	}
	dir, request, enabled := s.preparationFor(run)
	if !enabled {
		return out, nil
	}
	out = preparationAvailability(dir, request, out)
	if !out.CanPrepare {
		return out, nil
	}
	published, err := s.tasks.GetReport(ctx, owner, id)
	if err != nil {
		return out, apiError(err)
	}
	if published.PublishedAt.IsZero() || published.JSONRef != request.ReportHash || published.SnapshotRef != request.SnapshotHash {
		return out, taskapi.ErrInvalidInput
	}
	request.PublishedAt = published.PublishedAt.UTC().Format(time.RFC3339Nano)
	readArtifact := func(digest string) ([]byte, error) {
		meta, err := s.tasks.Artifact(ctx, owner, id, digest)
		if err != nil {
			return nil, apiError(err)
		}
		if meta.Size <= 0 || meta.Size > history.MaxEnvelopeBytes {
			return nil, taskapi.ErrInvalidInput
		}
		return s.runtime.historyFiles.Get(artifacts.Ref{SHA256: meta.SHA256, Size: meta.Size})
	}
	report, err := readArtifact(request.ReportHash)
	if err != nil {
		return out, err
	}
	analysis, err := readArtifact(request.AnalysisHash)
	if err != nil {
		return out, err
	}
	if err = writeInvestigationPreparation(dir, request, report, analysis); err != nil {
		return out, err
	}
	out.Status, out.Reason, out.CanPrepare = "preparing", "", false
	return out, nil
}

func writeInvestigationPreparation(dir string, request investigationPreparation, report, analysis []byte) error {
	_, publishErr := time.Parse(time.RFC3339Nano, request.PublishedAt)
	if !investigationDigest.MatchString(request.SnapshotHash) || snapshot.Digest(report) != request.ReportHash ||
		snapshot.Digest(analysis) != request.AnalysisHash || publishErr != nil {
		return taskapi.ErrInvalidInput
	}
	control, err := json.Marshal(request)
	if err != nil {
		return err
	}
	for _, file := range []struct {
		suffix string
		body   []byte
	}{{".report.json", report}, {".analysis.json", analysis}, {".request.json", control}} {
		if err = writePreparationFile(dir, request.key()+file.suffix, file.body); err != nil {
			return err
		}
	}
	return nil
}

func writePreparationFile(dir, name string, raw []byte) error {
	file, err := os.CreateTemp(dir, ".investigation-*")
	if err != nil {
		return err
	}
	defer os.Remove(file.Name())
	_, err = file.Write(raw)
	closeErr := file.Close()
	if err != nil {
		return err
	}
	if closeErr != nil {
		return closeErr
	}
	// Publish the small request last. Until it exists the private worker has
	// no work to claim. Concurrent requests use the same content-bound bytes.
	return os.Rename(file.Name(), filepath.Join(dir, name))
}
