package runtimeapp

import (
	"context"
	"errors"
	"finrun/internal/taskstore"
)

func (r *Runtime) processHistoryMigrations(ctx context.Context) {
	if !r.cfg.HistoryEnabled {
		return
	}
	jobs, err := r.tasks.HistoryMonitorMigrations(ctx, "")
	if err != nil {
		return
	}
	for _, j := range jobs {
		if ctx.Err() != nil {
			return
		}
		switch j.Status {
		case "pending":
			err = r.tasks.BeginHistoryMigrationQuery(ctx, j)
		case "querying":
			q, e := r.tasks.GetHistory(ctx, j.OwnerID, j.QueryID)
			if e != nil {
				continue
			}
			if q.Status == "succeeded" {
				_, err = r.tasks.InstallMigratedHistoryMonitor(ctx, j)
			} else if q.Status == "failed" || q.Status == "cancelled" || q.Status == "interrupted" {
				err = r.tasks.SetHistoryMigrationState(ctx, j.LegacyID, "failed", "MIGRATION_SOURCE_QUERY_FAILED")
			}
		case "checking":
			if j.CheckID == "" {
				c, _, e := r.tasks.BeginHistoryCheck(ctx, j.OwnerID, j.MonitorID, "create")
				err = e
				if e == nil {
					err = r.tasks.LinkHistoryMigrationCheck(ctx, j, c)
				}
			} else {
				err = r.tasks.AdvanceHistoryMigrationCheck(ctx, j, r.modelMode())
			}
		case "researching":
			q, e := r.tasks.GetHistory(ctx, j.OwnerID, j.ResearchID)
			if e == nil && (q.Status == "failed" || q.Status == "cancelled" || q.Status == "interrupted") {
				err = r.tasks.SetHistoryMigrationState(ctx, j.LegacyID, "failed", "MIGRATION_BASELINE_RESEARCH_FAILED")
			}
		}
		// Admission pressure is transient; never create a fresh query/key or
		// silently retry a source/model failure after it has been journaled.
		if err != nil && !errors.Is(err, taskstore.ErrQueueFull) {
			_ = r.tasks.SetHistoryMigrationState(ctx, j.LegacyID, "failed", "MIGRATION_REQUIRES_REVIEW")
		}
		err = nil
	}
}
