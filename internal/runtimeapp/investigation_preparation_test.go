package runtimeapp

import (
	"encoding/json"
	"os"
	"path/filepath"
	"strings"
	"testing"

	"finrun/internal/snapshot"
	"finrun/internal/taskapi"
)

func TestInvestigationPreparationIsContentBoundAndProjectsTerminalStatus(t *testing.T) {
	dir := t.TempDir()
	report, analysis := []byte(`{"report":"bound"}`), []byte(`{"analysis":"frozen"}`)
	request := investigationPreparation{
		SchemaVersion: preparationRequestVersion, SnapshotHash: strings.Repeat("a", 64),
		ReportHash: snapshot.Digest(report), AnalysisHash: snapshot.Digest(analysis), PublishedAt: "2026-12-03T00:00:00Z",
	}
	start := taskapi.InvestigationAvailability{Status: "unavailable", Reason: "evidence_unavailable"}
	if out := preparationAvailability(dir, request, start); !out.CanPrepare || out.Status != "unavailable" {
		t.Fatal("absent preparation request", out)
	}
	if err := writeInvestigationPreparation(dir, request, report, []byte("wrong analysis")); err == nil {
		t.Fatal("wrong analysis input passed")
	}
	if err := writeInvestigationPreparation(dir, request, report, analysis); err != nil {
		t.Fatal(err)
	}
	if err := writeInvestigationPreparation(dir, request, report, analysis); err != nil {
		t.Fatal("identical preparation was not repeatable", err)
	}
	if out := preparationAvailability(dir, request, start); out.Status != "preparing" || out.CanPrepare {
		t.Fatal("queued request was not reported", out)
	}
	status := map[string]string{"schema_version": preparationStatusVersion,
		"parent_snapshot_sha256": request.SnapshotHash, "parent_report_sha256": request.ReportHash,
		"analysis_sha256": request.AnalysisHash, "status": "unavailable", "reason": "filing_period_mismatch"}
	for _, digest := range []string{strings.Repeat("f", 64), request.ReportHash} {
		status["parent_report_sha256"] = digest
		raw, err := json.Marshal(status)
		if err != nil {
			t.Fatal(err)
		}
		if err = os.WriteFile(filepath.Join(dir, request.key()+".status.json"), raw, 0600); err != nil {
			t.Fatal(err)
		}
		out := preparationAvailability(dir, request, start)
		if digest != request.ReportHash && out.Status != "preparing" ||
			digest == request.ReportHash && (out.Status != "unavailable" || out.Reason != "evidence_period_mismatch") {
			t.Fatal("terminal state lost or applied to the wrong parent", out)
		}
	}
}
