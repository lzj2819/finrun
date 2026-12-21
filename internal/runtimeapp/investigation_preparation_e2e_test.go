package runtimeapp

import (
	"context"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"testing"

	"finrun/internal/taskstore"
)

// The online pilot already verifies this public envelope. Its pre-frozen
// test parent bypasses source dispatch and needs the same provenance pointer
// that normal research stores in FreezeHistoryAnalysis.
func exercisePilotOfficialPreparation(t *testing.T, ctx context.Context, r *Runtime, store controlStore,
	parent taskstore.Run, envelope, output, pdf, pdfHash string) {
	t.Helper()
	check := func(err error) {
		t.Helper()
		if err != nil {
			t.Fatal(err)
		}
	}
	updated, err := r.pool.Exec(ctx, `UPDATE app.runs SET analysis_ref=$1 WHERE id=$2 AND owner_id=$3 AND deployment=$4`,
		envelope, parent.ID, parent.OwnerID, r.cfg.Deployment)
	check(err)
	if updated.RowsAffected() != 1 {
		t.Fatal("the controlled parent's verified source was not linked")
	}
	queue := filepath.Join(output, "preparation-queue")
	cache := filepath.Join(output, "preparation-cache")
	check(os.Mkdir(queue, 0700))
	check(os.Mkdir(cache, 0700))
	r.cfg.InvestigationPreparationDir = queue
	before, err := store.InvestigationAvailability(ctx, parent.OwnerID, parent.ID)
	check(err)
	if !before.CanPrepare || before.Reason != "evidence_unavailable" {
		t.Fatal("the public parent did not offer evidence preparation", before)
	}
	for range 2 {
		queued, err := store.PrepareInvestigation(ctx, parent.OwnerID, parent.ID)
		check(err)
		if queued.Status != "preparing" || queued.CanPrepare {
			t.Fatal("the public parent did not share its queued preparation", queued)
		}
	}
	jobs, err := filepath.Glob(filepath.Join(queue, "*.request.json"))
	check(err)
	if len(jobs) != 1 {
		t.Fatal("evidence preparation did not create one bounded request")
	}
	scriptDir, err := filepath.Abs("../../scripts")
	check(err)
	const runWorker = `
import asyncio, json, sys
from hashlib import sha256
from pathlib import Path

import httpx

scripts, job_path, cache, registry, pdf, expected = sys.argv[1:]
sys.path.insert(0, scripts)
from prepare_cninfo_investigation_queue import load_job, process_job, published_job_report
from prepare_report_investigation_evidence import parent_context
from finrun_data.cninfo_filing import frozen_filing, prepare_pdf

job, cache, registry = Path(job_path), Path(cache), Path(registry)
key = job.name.removesuffix('.request.json')
source = (job.parent / (key + '.analysis.json')).read_bytes()
report = published_job_report((job.parent / (key + '.report.json')).read_bytes(), load_job(job, key))
identity, _, _, period, _ = parent_context(report, report['reading']['latest_period_end'])
digest = sha256(source).hexdigest()

async def verify():
    announcement = await frozen_filing(source, digest, identity, period, report['history_input_hash'])
    await prepare_pdf(announcement, cache, local_pdf=Path(pdf), expected_pdf_hash=expected)
    def external_request(_):
        raise AssertionError('isolated preparation must use the pinned official PDF')
    async with httpx.AsyncClient(transport=httpx.MockTransport(external_request)) as client:
        result = await process_job(job, cache, registry, client=client)
    print(json.dumps(result, ensure_ascii=False))
    assert result['status'] == 'ready' and result['document_sha256'] == expected and result['network_requests'] == 0

asyncio.run(verify())
`
	command := exec.CommandContext(ctx, os.Getenv("FINRUN_PILOT_PYTHON"), "-c", runWorker,
		scriptDir, jobs[0], cache, r.cfg.InvestigationEvidenceDir, pdf, pdfHash)
	for _, entry := range os.Environ() {
		if !strings.HasPrefix(entry, "FINRUN_PILOT_MODEL_") && !strings.HasPrefix(entry, "DEEPSEEK_") {
			command.Env = append(command.Env, entry)
		}
	}
	log, err := command.CombinedOutput()
	check(os.WriteFile(filepath.Join(output, "official-evidence-preparation.log"), log, 0600))
	check(err)
	after, err := store.InvestigationAvailability(ctx, parent.OwnerID, parent.ID)
	check(err)
	if after.Status != "ready" || after.CanPrepare {
		t.Fatal("verified official evidence did not open the investigation", after)
	}
}
