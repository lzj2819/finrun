package taskstore

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"sync"
	"sync/atomic"
	"testing"
)

func reportFixture(t *testing.T, ctx context.Context, s *Store, a Attempt) ReportInput {
	t.Helper()
	in := ReportInput{JSONRef: digest("report-json"), MarkdownRef: digest("report-md"), SnapshotRef: digest("snapshot"), Quality: "complete", ModelRef: digest("model-result")}
	items := []Artifact{{in.JSONRef, 20, "report_json"}, {in.MarkdownRef, 30, "report_markdown"}, {in.SnapshotRef, 40, "snapshot"}, {in.ModelRef, 50, "model_response"}}
	if err := s.RegisterArtifacts(ctx, a.ID, a.Token, items); err != nil {
		t.Fatal(err)
	}
	if err := s.FreezeSnapshot(ctx, a.ID, a.Token, in.SnapshotRef); err != nil {
		t.Fatal(err)
	}
	op, _, err := s.BeginOperation(ctx, a.ID, a.Token, "model.explain", "model-"+a.ID, "model", digest("explain"))
	if err != nil {
		t.Fatal(err)
	}
	if err = s.CompleteOperation(ctx, a.ID, a.Token, op.ID, in.ModelRef); err != nil {
		t.Fatal(err)
	}
	return in
}

func TestStepTokenDeterministicAndBound(t *testing.T) {
	a := stepToken("attempt-a", "explain", digest("request"))
	if a != stepToken("attempt-a", "explain", digest("request")) || !hashPattern.MatchString(a) {
		t.Fatal("permit token is not deterministic")
	}
	for _, changed := range []string{stepToken("attempt-b", "explain", digest("request")), stepToken("attempt-a", "compute", digest("request")), stepToken("attempt-a", "explain", digest("changed"))} {
		if a == changed {
			t.Fatal("permit does not bind all identity fields")
		}
	}
}

func TestPostgresS4GateConcurrentReplayAndSecrecy(t *testing.T) {
	ctx, s := dbStore(t)
	r := submitTest(t, ctx, s, "gates")
	a := startTest(t, ctx, s)
	const n = 24
	var wg sync.WaitGroup
	tokens := make(chan string, n)
	fail := make(chan error, n)
	for i := 0; i < n; i++ {
		wg.Add(1)
		go func() {
			defer wg.Done()
			p, err := s.Permit(ctx, a.ID, a.Token, "compute_basics", digest("inputs"))
			if err != nil {
				fail <- err
			} else {
				tokens <- p.Token
			}
		}()
	}
	wg.Wait()
	close(fail)
	close(tokens)
	for err := range fail {
		t.Fatal(err)
	}
	var clear string
	for token := range tokens {
		if clear != "" && clear != token {
			t.Fatal("gate replay changed token")
		}
		clear = token
	}
	info, err := s.ValidateStep(ctx, a.ID, a.Token, "compute_basics", clear)
	if err != nil || info.InputHash != digest("inputs") || info.Status != "granted" {
		t.Fatal("persisted permit invalid")
	}
	if _, err = s.Permit(ctx, a.ID, a.Token, "compute_basics", digest("changed")); !errors.Is(err, ErrConflict) {
		t.Fatal("logical step accepted changed inputs")
	}
	for _, invalid := range []struct{ step, permit, attempt string }{{"explain", clear, a.Token}, {"compute_basics", digest("forged"), a.Token}, {"compute_basics", clear, a.Token + "changed"}} {
		if _, err = s.ValidateStep(ctx, a.ID, invalid.attempt, invalid.step, invalid.permit); !errors.Is(err, ErrUnauthorized) {
			t.Fatal("invalid step authority accepted")
		}
	}
	var rows, events int
	var stored string
	if err = s.pool.QueryRow(ctx, `SELECT count(*) FROM app.steps WHERE run_id=$1`, r.ID).Scan(&rows); err != nil || rows != 1 {
		t.Fatal("gate duplicated")
	}
	if err = s.pool.QueryRow(ctx, `SELECT count(*) FROM app.run_events WHERE run_id=$1 AND kind='step_permitted'`, r.ID).Scan(&events); err != nil || events != 1 {
		t.Fatal("gate replay duplicated event")
	}
	if err = s.pool.QueryRow(ctx, `SELECT token_hash FROM app.steps WHERE run_id=$1`, r.ID).Scan(&stored); err != nil || stored != digest(clear) || stored == clear {
		t.Fatal("clear gate token persisted")
	}
	es, err := s.Events(ctx, "alice", r.ID, 0, 200)
	if err != nil {
		t.Fatal(err)
	}
	raw, _ := json.Marshal(es)
	if bytes.Contains(raw, []byte(clear)) || bytes.Contains(raw, []byte(a.Token)) {
		t.Fatal("credentials entered events")
	}
	if err = s.RecoverAttempt(ctx, a.ID, proofTest(a)); err != nil {
		t.Fatal(err)
	}
	if _, err = s.ValidateStep(ctx, a.ID, a.Token, "compute_basics", clear); !errors.Is(err, ErrUnauthorized) {
		t.Fatal("exited attempt permit still valid")
	}
}

func TestPostgresS4GateBudgetAndEpoch(t *testing.T) {
	ctx, s := dbStore(t)
	submitTest(t, ctx, s, "gate-guards")
	a := startTest(t, ctx, s)
	p, err := s.Permit(ctx, a.ID, a.Token, "explain", digest("explain"))
	if err != nil {
		t.Fatal(err)
	}
	if _, err = s.pool.Exec(ctx, `UPDATE app.runs SET active_elapsed_us=active_budget_us WHERE id=$1`, a.RunID); err != nil {
		t.Fatal(err)
	}
	if _, err = s.Permit(ctx, a.ID, a.Token, "validate", digest("validate")); !errors.Is(err, ErrBudget) {
		t.Fatal("expired active budget issued a new gate")
	}
	if _, err = s.ValidateStep(ctx, a.ID, a.Token, "explain", p.Token); err != nil {
		t.Fatal("budget expiry blocked reconciliation of an approved step")
	}
	if _, err = s.pool.Exec(ctx, `UPDATE app.runs SET epoch=epoch+1 WHERE id=$1`, a.RunID); err != nil {
		t.Fatal(err)
	}
	if _, err = s.ValidateStep(ctx, a.ID, a.Token, "explain", p.Token); !errors.Is(err, ErrUnauthorized) {
		t.Fatal("old epoch permit accepted")
	}
	if _, err = s.Permit(ctx, a.ID, a.Token, "validate", digest("validate")); !errors.Is(err, ErrUnauthorized) {
		t.Fatal("old epoch issued a permit")
	}
}

func TestPostgresS4CandidateIsNotPublishedAndReferencesAreChecked(t *testing.T) {
	ctx, s := dbStore(t)
	r := submitTest(t, ctx, s, "candidate")
	a := startTest(t, ctx, s)
	in := reportFixture(t, ctx, s, a)
	for _, bad := range []ReportInput{
		{JSONRef: digest("unregistered"), MarkdownRef: in.MarkdownRef, SnapshotRef: in.SnapshotRef, Quality: in.Quality, ModelRef: in.ModelRef},
		{JSONRef: in.JSONRef, MarkdownRef: in.MarkdownRef, SnapshotRef: in.JSONRef, Quality: in.Quality, ModelRef: in.ModelRef},
		{JSONRef: in.JSONRef, MarkdownRef: in.MarkdownRef, SnapshotRef: in.SnapshotRef, Quality: in.Quality, ModelRef: in.JSONRef},
	} {
		if err := s.StageReport(ctx, a.ID, a.Token, bad); !errors.Is(err, ErrConflict) {
			t.Fatal("candidate accepted unproven input")
		}
	}
	if err := s.StageReport(ctx, a.ID, a.Token, in); err != nil {
		t.Fatal(err)
	}
	if err := s.StageReport(ctx, a.ID, a.Token, in); err != nil {
		t.Fatal(err)
	}
	changed := in
	changed.Quality = "partial"
	if err := s.StageReport(ctx, a.ID, a.Token, changed); !errors.Is(err, ErrConflict) {
		t.Fatal("immutable candidate replaced")
	}
	got, err := s.Get(ctx, "alice", r.ID)
	if err != nil || got.Status != "running" || got.ReportRef != "" {
		t.Fatal("candidate marked task successful")
	}
	if _, err = s.GetReport(ctx, "alice", r.ID); !errors.Is(err, ErrNotFound) {
		t.Fatal("candidate exposed as a formal report")
	}
	active, err := s.Active(ctx)
	if err != nil || active == nil || active.ID != a.ID {
		t.Fatal("candidate released worker slot")
	}
	if _, err = s.GetReport(ctx, "bob", r.ID); !errors.Is(err, ErrNotFound) {
		t.Fatal("candidate metadata leaked")
	}
}

func TestPostgresS4PublicationAtomicConcurrentAndIdempotent(t *testing.T) {
	ctx, s := dbStore(t)
	r := submitTest(t, ctx, s, "publish")
	a := startTest(t, ctx, s)
	in := reportFixture(t, ctx, s, a)
	if err := s.StageReport(ctx, a.ID, a.Token, in); err != nil {
		t.Fatal(err)
	}
	proof := proofTest(a)
	for _, bad := range []ExitProof{
		{ContainerID: a.WorkerID, WorkerExited: true, ExitedAt: proof.ExitedAt},
		{ContainerID: "other", WorkerExited: true, WorkerRemoved: true, ExitedAt: proof.ExitedAt},
		{ContainerID: a.WorkerID, WorkerExited: true, WorkerRemoved: true, ExitedAt: proof.ExitedAt, ExitCode: 1},
	} {
		if err := s.CompleteReportAttempt(ctx, a.ID, a.Token, bad); !errors.Is(err, ErrConflict) {
			t.Fatal("unconfirmed or failed worker published a report")
		}
	}
	var passed atomic.Int32
	var wg sync.WaitGroup
	for i := 0; i < 16; i++ {
		wg.Add(1)
		go func() {
			defer wg.Done()
			if err := s.CompleteReportAttempt(ctx, a.ID, a.Token, proof); err == nil {
				passed.Add(1)
			}
		}()
	}
	wg.Wait()
	if passed.Load() != 16 {
		t.Fatalf("publication lost-response replay failed: %d", passed.Load())
	}
	got, err := s.GetReport(ctx, "alice", r.ID)
	if err != nil || got.JSONRef != in.JSONRef || got.MarkdownRef != in.MarkdownRef || got.AttemptID != a.ID || got.PublishedAt.IsZero() {
		t.Fatal("formal report missing")
	}
	run, err := s.Get(ctx, "alice", r.ID)
	if err != nil || run.Status != "succeeded" || run.ReportRef != in.JSONRef || run.ReportQuality != "complete" {
		t.Fatal("formal report and run disagree")
	}
	var count int
	if err = s.pool.QueryRow(ctx, `SELECT count(*) FROM app.run_events WHERE run_id=$1 AND kind='report_published'`, r.ID).Scan(&count); err != nil || count != 1 {
		t.Fatal("publication event duplicated")
	}
	if _, err = s.GetReport(ctx, "bob", r.ID); !errors.Is(err, ErrNotFound) {
		t.Fatal("cross-owner formal report visible")
	}
	bad := proof
	bad.ExitCode = 1
	if err = s.CompleteReportAttempt(ctx, a.ID, a.Token, bad); !errors.Is(err, ErrConflict) {
		t.Fatal("changed completion replay accepted")
	}
	if err = s.CompleteReportAttempt(ctx, a.ID, a.Token+"wrong", proof); !errors.Is(err, ErrUnauthorized) {
		t.Fatal("wrong historical token accepted")
	}
	submitTest(t, ctx, s, "next-run")
	next := startTest(t, ctx, s)
	if err = s.CompleteReportAttempt(ctx, a.ID, a.Token, proof); err != nil {
		t.Fatal("stable publication replay failed with next active run")
	}
	active, err := s.Active(ctx)
	if err != nil || active == nil || active.ID != next.ID {
		t.Fatal("publication replay released another run's slot")
	}
}

func TestPostgresS4PublicationRejectsUnknownAndStaleAttempt(t *testing.T) {
	ctx, s := dbStore(t)
	submitTest(t, ctx, s, "publish-guard")
	a := startTest(t, ctx, s)
	in := reportFixture(t, ctx, s, a)
	if err := s.StageReport(ctx, a.ID, a.Token, in); err != nil {
		t.Fatal(err)
	}
	op, _, err := s.BeginOperation(ctx, a.ID, a.Token, "tool.pending", "pending-"+a.ID, "tool", digest("pending"))
	if err != nil {
		t.Fatal(err)
	}
	if err = s.FailOperation(ctx, a.ID, a.Token, op.ID, "", false); err != nil {
		t.Fatal(err)
	}
	if err = s.CompleteReportAttempt(ctx, a.ID, a.Token, proofTest(a)); !errors.Is(err, ErrConflict) {
		t.Fatal("UNKNOWN child effect permitted publication")
	}
	if err = s.ReconcileOperation(ctx, a.ID, op.ID, ""); err != nil {
		t.Fatal(err)
	}
	if _, err = s.pool.Exec(ctx, `UPDATE app.runs SET epoch=epoch+1 WHERE id=$1`, a.RunID); err != nil {
		t.Fatal(err)
	}
	if err = s.CompleteReportAttempt(ctx, a.ID, a.Token, proofTest(a)); !errors.Is(err, ErrUnauthorized) {
		t.Fatal("old attempt published")
	}
	if _, err = s.GetReport(ctx, "alice", a.RunID); !errors.Is(err, ErrNotFound) {
		t.Fatal("guard failure published a report")
	}
}

func TestPostgresS4SixModelCallsStillPermitValidationAndPublication(t *testing.T) {
	ctx, s := dbStore(t)
	submitTest(t, ctx, s, "six-model-calls")
	a := startTest(t, ctx, s)
	in := reportFixture(t, ctx, s, a)
	for i := 1; i < 6; i++ {
		key := fmt.Sprintf("model.extra.%d", i)
		op, _, err := s.BeginOperation(ctx, a.ID, a.Token, key, key+"-"+a.ID, "model", digest(key))
		if err != nil {
			t.Fatal(err)
		}
		if err = s.CompleteOperation(ctx, a.ID, a.Token, op.ID, in.ModelRef); err != nil {
			t.Fatal(err)
		}
	}
	if _, _, err := s.BeginOperation(ctx, a.ID, a.Token, "model.seventh", "seventh-"+a.ID, "model", digest("seventh")); !errors.Is(err, ErrBudget) {
		t.Fatal("seventh call permitted")
	}
	p, err := s.Permit(ctx, a.ID, a.Token, "validate_report", digest("validated-inputs"))
	if err != nil {
		t.Fatal("model send limit blocked a local gate")
	}
	if _, err = s.ValidateStep(ctx, a.ID, a.Token, p.StepID, p.Token); err != nil {
		t.Fatal(err)
	}
	if err = s.StageReport(ctx, a.ID, a.Token, in); err != nil {
		t.Fatal(err)
	}
	if err = s.CompleteReportAttempt(ctx, a.ID, a.Token, proofTest(a)); err != nil {
		t.Fatal("six used model calls blocked valid publication")
	}
	got, err := s.Get(ctx, "alice", a.RunID)
	if err != nil || got.ModelBudgetUsed != 6 || got.Status != "succeeded" {
		t.Fatal("model budget or terminal state lost")
	}
}

func TestPostgresS4PublicationRollbackAndTimeBudget(t *testing.T) {
	ctx, s := dbStore(t)
	submitTest(t, ctx, s, "publication-rollback")
	a := startTest(t, ctx, s)
	in := reportFixture(t, ctx, s, a)
	if err := s.StageReport(ctx, a.ID, a.Token, in); err != nil {
		t.Fatal(err)
	}
	// Reject only this test's publication event after every other publication
	// write. This proves the entire outcome, including the slot, rolls back.
	fn := "reject_" + a.ID
	ddl := fmt.Sprintf(`CREATE FUNCTION app.%s() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN IF NEW.run_id='%s' AND NEW.kind='report_published' THEN RAISE EXCEPTION 'injected publication failure'; END IF; RETURN NEW; END $$; CREATE TRIGGER %s BEFORE INSERT ON app.run_events FOR EACH ROW EXECUTE FUNCTION app.%s()`, fn, a.RunID, fn, fn)
	if _, err := s.pool.Exec(ctx, ddl); err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() {
		_, _ = s.pool.Exec(context.Background(), `DROP TRIGGER IF EXISTS `+fn+` ON app.run_events; DROP FUNCTION IF EXISTS app.`+fn+`()`)
	})
	if err := s.CompleteReportAttempt(ctx, a.ID, a.Token, proofTest(a)); err == nil {
		t.Fatal("injected publication failure ignored")
	}
	if _, err := s.GetReport(ctx, "alice", a.RunID); !errors.Is(err, ErrNotFound) {
		t.Fatal("failed transaction exposed report")
	}
	active, err := s.Active(ctx)
	if err != nil || active == nil || active.ID != a.ID || active.Status != "running" || active.Run.Status != "running" {
		t.Fatal("failed publication partially committed")
	}
	if _, err = s.pool.Exec(ctx, `DROP TRIGGER `+fn+` ON app.run_events; DROP FUNCTION app.`+fn+`() `); err != nil {
		t.Fatal(err)
	}
	if _, err = s.pool.Exec(ctx, `UPDATE app.runs SET active_elapsed_us=active_budget_us WHERE id=$1`, a.RunID); err != nil {
		t.Fatal(err)
	}
	if err = s.CompleteReportAttempt(ctx, a.ID, a.Token, proofTest(a)); !errors.Is(err, ErrBudget) {
		t.Fatal("time-expired task published")
	}
	active, err = s.Active(ctx)
	if err != nil || active == nil || active.Run.ActiveElapsedUS < active.Run.ActiveBudgetUS {
		t.Fatal("failed budget check discarded time watermark")
	}
}
