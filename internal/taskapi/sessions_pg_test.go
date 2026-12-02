package taskapi

import (
	"context"
	"errors"
	"os"
	"testing"
	"time"

	"github.com/jackc/pgx/v5/pgconn"
	"github.com/jackc/pgx/v5/pgxpool"
)

func TestPostgresSessionsSurviveRepositoryRestart(t *testing.T) {
	dsn := os.Getenv("FINRUN_S3_TEST_DSN")
	if dsn == "" {
		t.Skip("FINRUN_S3_TEST_DSN is required for a real PostgreSQL session test")
	}
	ctx, cancel := context.WithTimeout(context.Background(), 15*time.Second)
	defer cancel()
	pool, err := pgxpool.New(ctx, dsn)
	if err != nil {
		t.Fatal("cannot configure test session database")
	}
	defer pool.Close()
	repo := NewPGSessionRepository(pool)
	if err = repo.Migrate(ctx); err != nil {
		var databaseError *pgconn.PgError
		if errors.As(err, &databaseError) {
			t.Fatalf("session migration failed: SQLSTATE=%s message=%s", databaseError.Code, databaseError.Message)
		}
		t.Fatalf("session migration failed (%T)", err)
	}
	random, err := randomToken()
	if err != nil {
		t.Fatal(err)
	}
	sess := Session{TokenHash: hash(random), OwnerID: "local-a", CSRFHash: hash(random + "csrf"), ExpiresAt: time.Now().UTC().Add(time.Hour).Truncate(time.Microsecond)}
	defer repo.Delete(context.Background(), sess.TokenHash)
	if err = repo.Save(ctx, sess); err != nil {
		t.Fatal("session save failed")
	}
	if err = repo.Save(ctx, sess); err == nil {
		t.Fatal("same token hash replaced an existing session")
	}
	// A separate pool/repository imitates reconnecting after process restart.
	pool2, err := pgxpool.New(ctx, dsn)
	if err != nil {
		t.Fatal("session reconnect failed")
	}
	defer pool2.Close()
	reconnected := NewPGSessionRepository(pool2)
	got, err := reconnected.Get(ctx, sess.TokenHash)
	if err != nil || got.TokenHash != sess.TokenHash || got.OwnerID != sess.OwnerID || got.CSRFHash != sess.CSRFHash || !got.ExpiresAt.Equal(sess.ExpiresAt) {
		t.Fatal("persisted hash-only session not preserved across reconnect")
	}
	if err = reconnected.Delete(ctx, sess.TokenHash); err != nil {
		t.Fatal("session revocation failed")
	}
	if _, err = repo.Get(ctx, sess.TokenHash); !errors.Is(err, ErrNotFound) {
		t.Fatal("old repository accepted revoked session")
	}
	sess.ExpiresAt = time.Now().UTC().Add(-time.Minute)
	if err = repo.Save(ctx, sess); err != nil {
		t.Fatal("expired session fixture save failed")
	}
	if _, err = reconnected.Get(ctx, sess.TokenHash); !errors.Is(err, ErrNotFound) {
		t.Fatal("database returned expired session")
	}
	sess.OwnerID = "forged-owner"
	if err = repo.Save(ctx, sess); !errors.Is(err, ErrInvalidInput) {
		t.Fatal("session repository accepted unsupported user")
	}
}
