package taskapi

import (
	"context"
	"errors"

	"github.com/jackc/pgx/v5"
	"github.com/jackc/pgx/v5/pgxpool"
)

// PGSessionRepository persists only random-token digests. It is independent of
// the task-state schema so API sessions cannot grant internal attempt rights.
type PGSessionRepository struct{ pool *pgxpool.Pool }

func NewPGSessionRepository(pool *pgxpool.Pool) *PGSessionRepository {
	return &PGSessionRepository{pool: pool}
}

func (p *PGSessionRepository) Migrate(ctx context.Context) error {
	if p.pool == nil {
		return errors.New("session database is not configured")
	}
	tx, err := p.pool.Begin(ctx)
	if err != nil {
		return err
	}
	defer tx.Rollback(ctx)
	// Shared with taskstore.Migrate: IF NOT EXISTS does not eliminate the
	// PostgreSQL catalog race when two fresh processes create the same schema.
	if _, err = tx.Exec(ctx, `SELECT pg_advisory_xact_lock(723906130)`); err != nil {
		return err
	}
	_, err = tx.Exec(ctx, `CREATE SCHEMA IF NOT EXISTS app;
CREATE TABLE IF NOT EXISTS app.api_sessions (
  token_hash text PRIMARY KEY CHECK (token_hash ~ '^[0-9a-f]{64}$'),
  owner_id text NOT NULL CHECK (owner_id IN ('local-a','local-b')),
  csrf_hash text NOT NULL CHECK (csrf_hash ~ '^[0-9a-f]{64}$'),
  expires_at timestamptz NOT NULL,
  created_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE INDEX IF NOT EXISTS api_sessions_expiry ON app.api_sessions(expires_at);`)
	if err != nil {
		return err
	}
	return tx.Commit(ctx)
}

func (p *PGSessionRepository) Save(ctx context.Context, sess Session) error {
	if p.pool == nil {
		return errors.New("session database is not configured")
	}
	if !digestPattern.MatchString(sess.TokenHash) || !digestPattern.MatchString(sess.CSRFHash) || sess.OwnerID != "local-a" && sess.OwnerID != "local-b" || sess.ExpiresAt.IsZero() {
		return ErrInvalidInput
	}
	// Insert exclusively: a cryptographic collision cannot replace an identity.
	_, err := p.pool.Exec(ctx, `INSERT INTO app.api_sessions(token_hash,owner_id,csrf_hash,expires_at) VALUES($1,$2,$3,$4)`, sess.TokenHash, sess.OwnerID, sess.CSRFHash, sess.ExpiresAt)
	return err
}

func (p *PGSessionRepository) Get(ctx context.Context, tokenHash string) (Session, error) {
	if p.pool == nil {
		return Session{}, errors.New("session database is not configured")
	}
	if !digestPattern.MatchString(tokenHash) {
		return Session{}, ErrNotFound
	}
	var sess Session
	err := p.pool.QueryRow(ctx, `SELECT token_hash,owner_id,csrf_hash,expires_at FROM app.api_sessions WHERE token_hash=$1 AND expires_at>clock_timestamp()`, tokenHash).Scan(&sess.TokenHash, &sess.OwnerID, &sess.CSRFHash, &sess.ExpiresAt)
	if errors.Is(err, pgx.ErrNoRows) {
		return Session{}, ErrNotFound
	}
	return sess, err
}

func (p *PGSessionRepository) Delete(ctx context.Context, tokenHash string) error {
	if p.pool == nil {
		return errors.New("session database is not configured")
	}
	if !digestPattern.MatchString(tokenHash) {
		return ErrInvalidInput
	}
	_, err := p.pool.Exec(ctx, `DELETE FROM app.api_sessions WHERE token_hash=$1`, tokenHash)
	return err
}
