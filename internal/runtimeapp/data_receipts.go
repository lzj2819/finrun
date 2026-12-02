package runtimeapp

import (
	"context"
	"encoding/json"
	"errors"
	"finrun/internal/artifacts"
	"finrun/internal/dataapi"
	"finrun/internal/taskstore"
	"time"
)

// A completed operation can safely release execution resources even if its
// result acknowledgement response is lost. This separate persistent outbox
// retries only receipt delivery, never the financial source request.
func (r *Runtime) migrateReceipts(ctx context.Context) error {
	tx, e := r.pool.Begin(ctx)
	if e != nil {
		return e
	}
	defer tx.Rollback(ctx)
	if _, e = tx.Exec(ctx, `SELECT pg_advisory_xact_lock(723906130)`); e != nil {
		return e
	}
	if _, e = tx.Exec(ctx, `CREATE TABLE IF NOT EXISTS app.data_receipts(operation_id text PRIMARY KEY REFERENCES app.operations(id),attempt_id text NOT NULL REFERENCES app.attempts(id),instance_id text NOT NULL,physical_id text NOT NULL,receipt_sha256 text NOT NULL,artifact_sha256 text NOT NULL,size_bytes integer NOT NULL,state text NOT NULL CHECK(state IN ('pending','acked','expired_instance')),created_at timestamptz NOT NULL DEFAULT clock_timestamp())`); e != nil {
		return e
	}
	return tx.Commit(ctx)
}
func (r *Runtime) rememberReceipt(ctx context.Context, a taskstore.Attempt, opID string, v dataapi.View, ref artifacts.Ref) error {
	if !dataapi.Terminal(v) || v.ReceiptSHA256 == "" {
		return errors.New("cannot journal an unconfirmed receipt")
	}
	_, e := r.pool.Exec(ctx, `INSERT INTO app.data_receipts(operation_id,attempt_id,instance_id,physical_id,receipt_sha256,artifact_sha256,size_bytes,state) VALUES($1,$2,$3,$4,$5,$6,$7,'pending') ON CONFLICT(operation_id) DO NOTHING`, opID, a.ID, v.InstanceID, v.OperationID, v.ReceiptSHA256, ref.SHA256, ref.Size)
	return e
}
func (r *Runtime) deliverReceipt(ctx context.Context, client *dataapi.Client, opID string, v dataapi.View) error {
	e := client.Ack(ctx, v)
	var remote *dataapi.ServiceError
	if errors.As(e, &remote) && remote.Code == "OPERATION_ACKED" {
		e = nil
	}
	if e != nil {
		return e
	}
	_, e = r.pool.Exec(ctx, `UPDATE app.data_receipts SET state='acked' WHERE operation_id=$1 AND receipt_sha256=$2`, opID, v.ReceiptSHA256)
	return e
}
func (r *Runtime) retryReceipts(ctx context.Context) error {
	rows, e := r.pool.Query(ctx, `SELECT d.operation_id,d.instance_id,d.artifact_sha256,d.size_bytes,r.input_contract FROM app.data_receipts d JOIN app.attempts a ON a.id=d.attempt_id JOIN app.runs r ON r.id=a.run_id WHERE r.deployment=$1 AND d.state='pending' ORDER BY d.created_at LIMIT 16`, r.cfg.Deployment)
	if e != nil {
		return e
	}
	type receipt struct {
		id, instance, hash string
		size               int
		contract           string
	}
	pending := []receipt{}
	for rows.Next() {
		var p receipt
		if e = rows.Scan(&p.id, &p.instance, &p.hash, &p.size, &p.contract); e != nil {
			rows.Close()
			return e
		}
		pending = append(pending, p)
	}
	rows.Close()
	if e = rows.Err(); e != nil {
		return e
	}
	if len(pending) == 0 {
		return nil
	}
	c, cancel := context.WithTimeout(ctx, 3*time.Second)
	defer cancel()
	client, e := dataapi.New(r.cfg.DataURL, r.cfg.DataToken)
	if e != nil {
		return e
	}
	if e = client.Connect(c); e != nil {
		return e
	}
	for _, p := range pending {
		if client.InstanceID() != p.instance {
			_, e = r.pool.Exec(c, `UPDATE app.data_receipts SET state='expired_instance' WHERE operation_id=$1`, p.id)
			if e != nil {
				return e
			}
			continue
		}
		raw, e := r.objectStore(taskstore.Run{InputContract: p.contract}).Get(artifacts.Ref{SHA256: p.hash, Size: p.size})
		if e != nil {
			return e
		}
		var v dataapi.View
		if e = json.Unmarshal(raw, &v); e != nil {
			return e
		}
		if e = r.deliverReceipt(c, client, p.id, v); e != nil {
			return e
		}
	}
	return nil
}
