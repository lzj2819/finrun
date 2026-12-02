package taskstore

import (
	"context"
	"encoding/json"
	"errors"

	"github.com/jackc/pgx/v5"
)

const monitorCheckCols = `id,monitor_id,trigger,status,started_at,finished_at,data_operation_id,data_service_instance_id,result_ref,result_size,execution_exited,acked,service_exited,not_dispatched,version_id,error_code`

func scanMonitorCheck(row pgx.Row) (MonitorCheck, error) {
	var c MonitorCheck
	err := row.Scan(&c.ID, &c.MonitorID, &c.Trigger, &c.Status, &c.StartedAt, &c.FinishedAt, &c.DataOperationID, &c.DataServiceInstanceID, &c.ResultRef, &c.ResultSize, &c.ExecutionExited, &c.ACKed, &c.ServiceExited, &c.NotDispatched, &c.VersionID, &c.ErrorCode)
	if errors.Is(err, pgx.ErrNoRows) {
		err = ErrNotFound
	}
	return c, err
}

func (s *Store) BeginMonitorCheck(ctx context.Context, owner, id, trigger string) (MonitorCheck, bool, error) {
	if trigger != "create" && trigger != "manual" && trigger != "startup" && trigger != "scheduled" {
		return MonitorCheck{}, false, ErrInvalid
	}
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return MonitorCheck{}, false, err
	}
	defer tx.Rollback(ctx)
	// The short admission lock also serializes company-level manual cooldown
	// across source modes and removed/re-created subscriptions.
	if _, err = s.lockMeta(ctx, tx); err != nil {
		return MonitorCheck{}, false, err
	}
	m, err := s.monitorForUpdate(ctx, tx, owner, id)
	if err != nil {
		return MonitorCheck{}, false, err
	}
	if !m.Enabled || m.RemovedAt != nil {
		return MonitorCheck{}, false, ErrMonitorDisabled
	}
	c, err := scanMonitorCheck(tx.QueryRow(ctx, `SELECT `+monitorCheckCols+` FROM app.monitor_checks WHERE monitor_id=$1 AND finished_at IS NULL`, id))
	if err == nil {
		c.Monitor = m
		return c, false, nil
	}
	if !errors.Is(err, ErrNotFound) {
		return c, false, err
	}
	if trigger == "manual" {
		var cooling bool
		if err = tx.QueryRow(ctx, `SELECT EXISTS(SELECT 1 FROM app.monitor_checks c JOIN app.monitors m ON m.id=c.monitor_id WHERE m.deployment=$1 AND m.owner_id=$2 AND m.company_code=$3 AND c.trigger='manual' AND c.started_at>clock_timestamp()-interval '60 seconds')`, s.deployment, owner, m.CompanyCode).Scan(&cooling); err != nil {
			return c, false, err
		}
		if cooling {
			return c, false, ErrCheckCooldown
		}
	}
	checkID, err := newID("mc_")
	if err != nil {
		return c, false, err
	}
	if _, err = tx.Exec(ctx, `INSERT INTO app.monitor_checks(id,monitor_id,trigger) VALUES($1,$2,$3)`, checkID, id, trigger); err != nil {
		return c, false, err
	}
	if _, err = tx.Exec(ctx, `UPDATE app.monitors SET last_checked_at=clock_timestamp(),last_check_state='checking',updated_at=clock_timestamp() WHERE id=$1`, id); err != nil {
		return c, false, err
	}
	c, err = scanMonitorCheck(tx.QueryRow(ctx, `SELECT `+monitorCheckCols+` FROM app.monitor_checks WHERE id=$1`, checkID))
	if err != nil {
		return c, false, err
	}
	c.Monitor = m
	return c, true, tx.Commit(ctx)
}

// lockCheck follows monitor -> check. These controller-only journal writes do
// not acquire admission/run locks after taking a monitor lock.
func (s *Store) lockCheck(ctx context.Context, tx pgx.Tx, id string) (MonitorCheck, error) {
	var monitorID string
	err := tx.QueryRow(ctx, `SELECT c.monitor_id FROM app.monitor_checks c JOIN app.monitors m ON m.id=c.monitor_id WHERE c.id=$1 AND m.deployment=$2`, id, s.deployment).Scan(&monitorID)
	if errors.Is(err, pgx.ErrNoRows) {
		return MonitorCheck{}, ErrNotFound
	}
	if err != nil {
		return MonitorCheck{}, err
	}
	m, err := scanMonitor(tx.QueryRow(ctx, `SELECT `+monitorCols+` FROM app.monitors WHERE id=$1 FOR UPDATE`, monitorID))
	if err != nil {
		return MonitorCheck{}, err
	}
	c, err := scanMonitorCheck(tx.QueryRow(ctx, `SELECT `+monitorCheckCols+` FROM app.monitor_checks WHERE id=$1 FOR UPDATE`, id))
	c.Monitor = m
	return c, err
}

func (s *Store) BindCheckOperation(ctx context.Context, checkID, operationID, instanceID string) error {
	if !idPattern.MatchString(operationID) || (instanceID != "" && !idPattern.MatchString(instanceID)) {
		return ErrInvalid
	}
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return err
	}
	defer tx.Rollback(ctx)
	c, err := s.lockCheck(ctx, tx, checkID)
	if err != nil {
		return err
	}
	if c.FinishedAt != nil || c.ExecutionExited {
		return ErrConflict
	}
	if (c.DataOperationID != "" && c.DataOperationID != operationID) || (c.DataServiceInstanceID != "" && instanceID != "" && c.DataServiceInstanceID != instanceID) {
		return ErrConflict
	}
	if _, err = tx.Exec(ctx, `UPDATE app.monitor_checks SET data_operation_id=$2,data_service_instance_id=CASE WHEN data_service_instance_id='' THEN $3 ELSE data_service_instance_id END WHERE id=$1`, checkID, operationID, instanceID); err != nil {
		return err
	}
	return tx.Commit(ctx)
}

func (s *Store) SetCheckReceipt(ctx context.Context, checkID string, in MonitorCheckReceipt) error {
	if (in.ResultRef != "" && (!hashPattern.MatchString(in.ResultRef) || in.ResultSize <= 0 || in.ResultSize > 33554432)) || (in.ResultRef == "" && in.ResultSize != 0) || (in.ErrorCode != "" && !idPattern.MatchString(in.ErrorCode)) {
		return ErrInvalid
	}
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return err
	}
	defer tx.Rollback(ctx)
	c, err := s.lockCheck(ctx, tx, checkID)
	if err != nil {
		return err
	}
	if c.ResultRef != "" && in.ResultRef != "" && (c.ResultRef != in.ResultRef || c.ResultSize != in.ResultSize) {
		return ErrConflict
	}
	if c.FinishedAt != nil && ((in.ResultRef != "" && in.ResultRef != c.ResultRef) || (in.ErrorCode != "" && in.ErrorCode != c.ErrorCode)) {
		return ErrConflict
	}
	if (in.ACKed || in.ServiceExited || in.NotDispatched) && !in.ExecutionExited && !c.ExecutionExited {
		return ErrConflict
	}
	if (in.NotDispatched && (in.ACKed || c.ACKed)) || (in.ACKed && c.NotDispatched) {
		return ErrConflict
	}
	if in.ServiceExited && c.DataServiceInstanceID == "" {
		return ErrConflict
	}
	if _, err = tx.Exec(ctx, `UPDATE app.monitor_checks SET result_ref=CASE WHEN result_ref='' THEN $2 ELSE result_ref END,result_size=CASE WHEN result_ref='' THEN $3 ELSE result_size END,execution_exited=execution_exited OR $4,acked=acked OR $5,service_exited=service_exited OR $6,error_code=CASE WHEN $7<>'' THEN $7 ELSE error_code END,not_dispatched=not_dispatched OR $8 WHERE id=$1`, checkID, in.ResultRef, in.ResultSize, in.ExecutionExited, in.ACKed, in.ServiceExited, in.ErrorCode, in.NotDispatched); err != nil {
		return err
	}
	return tx.Commit(ctx)
}

func (s *Store) FinishMonitorCheck(ctx context.Context, checkID string, in MonitorCheckResult) (MonitorVersion, error) {
	if (in.ErrorCode != "" && !idPattern.MatchString(in.ErrorCode)) || (in.Observation == nil && in.ErrorCode == "") || (in.Observation != nil && (in.ErrorCode != "" || !validObservation(*in.Observation, false))) {
		return MonitorVersion{}, ErrInvalid
	}
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return MonitorVersion{}, err
	}
	defer tx.Rollback(ctx)
	c, err := s.lockCheck(ctx, tx, checkID)
	if err != nil {
		return MonitorVersion{}, err
	}
	raw, _ := json.Marshal(in)
	resultHash := digest(string(raw))
	if c.FinishedAt != nil {
		var saved string
		if err = tx.QueryRow(ctx, `SELECT result_hash FROM app.monitor_checks WHERE id=$1`, checkID).Scan(&saved); err != nil {
			return MonitorVersion{}, err
		}
		if saved != resultHash {
			return MonitorVersion{}, ErrConflict
		}
		if c.VersionID == "" {
			return MonitorVersion{}, nil
		}
		return scanMonitorVersion(tx.QueryRow(ctx, `SELECT `+monitorVersionCols+` FROM app.monitor_versions WHERE id=$1`, c.VersionID))
	}
	if !c.ExecutionExited || (c.DataOperationID != "" && !c.ACKed && !c.ServiceExited && !c.NotDispatched) {
		return MonitorVersion{}, ErrConflict
	}
	var v MonitorVersion
	state := "failed"
	status := "failed"
	if in.Observation != nil {
		v, err = observeVersion(ctx, tx, c.Monitor, *in.Observation)
		if err != nil {
			return v, err
		}
		state = in.Observation.State
		status = "succeeded"
		if err = monitorEvent(ctx, tx, c.MonitorID, "version_discovered", v.ID, "", "", "", map[string]string{"period_end": v.PeriodEnd, "effective_hash": v.EffectiveHash, "announcement_identity": in.Observation.AnnouncementIdentity, "announcement_revision": in.Observation.AnnouncementRevision, "state": state}, in.Observation.AnnouncementIdentity, in.Observation.AnnouncementRevision); err != nil {
			return v, err
		}
		newer, e := newerMonitorVersion(ctx, tx, v.ID, c.Monitor.LatestDiscoveredVersionID)
		if e != nil {
			return v, e
		}
		if newer {
			if _, err = tx.Exec(ctx, `UPDATE app.monitors SET latest_discovered_version_id=$2 WHERE id=$1`, c.MonitorID, v.ID); err != nil {
				return v, err
			}
		}
	}
	if _, err = tx.Exec(ctx, `UPDATE app.monitor_checks SET status=$2,finished_at=clock_timestamp(),version_id=$3,error_code=$4,result_hash=$5 WHERE id=$1`, checkID, status, v.ID, in.ErrorCode, resultHash); err != nil {
		return v, err
	}
	if status == "succeeded" {
		_, err = tx.Exec(ctx, `UPDATE app.monitors SET last_success_at=clock_timestamp(),last_check_state=$2,last_check_version_id=$3,last_error_code='',last_error_at=NULL,updated_at=clock_timestamp() WHERE id=$1`, c.MonitorID, state, v.ID)
	} else {
		_, err = tx.Exec(ctx, `UPDATE app.monitors SET last_check_state='failed',last_check_version_id='',last_error_code=$2,last_error_at=clock_timestamp(),updated_at=clock_timestamp() WHERE id=$1`, c.MonitorID, in.ErrorCode)
	}
	if err != nil {
		return v, err
	}
	return v, tx.Commit(ctx)
}

func (s *Store) ListOpenChecks(ctx context.Context) ([]MonitorCheck, error) {
	rows, err := s.pool.Query(ctx, `SELECT c.id FROM app.monitor_checks c JOIN app.monitors m ON m.id=c.monitor_id WHERE m.deployment=$1 AND c.finished_at IS NULL ORDER BY c.started_at,c.id`, s.deployment)
	if err != nil {
		return nil, err
	}
	ids := []string{}
	for rows.Next() {
		var id string
		if err = rows.Scan(&id); err != nil {
			rows.Close()
			return nil, err
		}
		ids = append(ids, id)
	}
	rows.Close()
	if err = rows.Err(); err != nil {
		return nil, err
	}
	out := []MonitorCheck{}
	for _, id := range ids {
		c, e := scanMonitorCheck(s.pool.QueryRow(ctx, `SELECT `+monitorCheckCols+` FROM app.monitor_checks WHERE id=$1`, id))
		if e != nil {
			return nil, e
		}
		c.Monitor, e = scanMonitor(s.pool.QueryRow(ctx, `SELECT `+monitorCols+` FROM app.monitors WHERE id=$1 AND deployment=$2`, c.MonitorID, s.deployment))
		if e != nil {
			return nil, e
		}
		out = append(out, c)
	}
	return out, nil
}
