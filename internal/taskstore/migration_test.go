package taskstore

import (
	"context"
	"os"
	"testing"
	"time"

	"github.com/jackc/pgx/v5/pgxpool"
)

// Keep a live task transaction open while a distinct controller pool repeats
// Migrate. The first transaction's RowExclusiveLock on app.runs would block
// even ALTER TABLE ... ADD COLUMN IF NOT EXISTS. A bounded success before that
// transaction ends proves that an up-to-date schema did not repeat the DDL.
func TestPostgresRepeatedMigrateDoesNotLockActiveTasks(t *testing.T) {
	ctx, s := dbStore(t)
	run := submitTest(t, ctx, s, "migration-active")
	active, err := s.pool.Begin(ctx)
	if err != nil {
		t.Fatal("could not open active task transaction")
	}
	defer active.Rollback(context.Background())
	if _, err = active.Exec(ctx, `UPDATE app.runs SET updated_at=clock_timestamp() WHERE id=$1`, run.ID); err != nil {
		t.Fatal(err)
	}
	// This is the same row that admission and Claim protect. A repeated
	// migration must not wait on a task's already-existing deployment row.
	if _, err = active.Exec(ctx, `SELECT deployment FROM app.runtime_meta WHERE deployment=$1 FOR UPDATE`, s.deployment); err != nil {
		t.Fatal(err)
	}
	otherPool, err := pgxpool.New(ctx, os.Getenv("FINRUN_TEST_DSN"))
	if err != nil {
		t.Fatal("could not open second PostgreSQL pool")
	}
	defer otherPool.Close()
	second, err := New(otherPool, s.deployment)
	if err != nil {
		t.Fatal(err)
	}
	bounded, cancel := context.WithTimeout(ctx, 2*time.Second)
	defer cancel()
	if err = second.Migrate(bounded); err != nil {
		t.Fatal("up-to-date migration blocked on active task transaction")
	}
	// The original transaction remains alive and can continue writing after
	// the other pool's migration has completed.
	if _, err = active.Exec(ctx, `UPDATE app.runs SET updated_at=clock_timestamp() WHERE id=$1`, run.ID); err != nil {
		t.Fatal("active transaction was aborted by migration")
	}
	if err = active.Commit(ctx); err != nil {
		t.Fatal("active task transaction did not commit")
	}
	if _, err = s.Get(ctx, "alice", run.ID); err != nil {
		t.Fatal("repeated migration lost task state")
	}
}
