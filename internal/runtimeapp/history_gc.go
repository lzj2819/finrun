package runtimeapp

import (
	"context"
	"errors"
	"fmt"
	"os"
	"time"

	"finrun/internal/artifacts"
	"finrun/internal/taskapi"
)

// gcGrace keeps a conservative window between an object's last write and its
// collection even though the quota lock already excludes concurrent freezes.
const gcGrace = 24 * time.Hour

// collectHistoryGarbage reclaims interrupted-freeze leftovers. It runs at
// monitor-loop startup and on the daily schedule; failures are telemetry, not
// fatal, because the store remains readable either way.
func (r *Runtime) collectHistoryGarbage(ctx context.Context) {
	if r.historyFiles == nil {
		return
	}
	lookup, cancel := context.WithTimeout(ctx, 15*time.Second)
	registered, err := r.tasks.HistoryArtifactRoots(lookup)
	cancel()
	if err != nil {
		code := "HISTORY_GC_FAILED"
		r.lastGCError.Store(&code)
		return
	}
	report, err := r.historyFiles.CollectGarbage(gcGrace, false, registered...)
	if err != nil {
		code := "HISTORY_GC_FAILED"
		if errors.Is(err, artifacts.ErrCorrupt) {
			code = "HISTORY_STORE_CORRUPT"
		}
		r.lastGCError.Store(&code)
		return
	}
	// Measurement record for the GC cost question: object counts and wall
	// time per pass, no bodies.
	fmt.Fprintf(os.Stderr, "history gc: receipts=%d reachable=%d orphans=%d reclaimed=%d pending=%d in %dms\n",
		report.Receipts, report.ReachableObjects, report.OrphanObjects, report.ReclaimedBytes, report.PendingDeleted, report.DurationMS)
	r.lastGC.Store(&report)
	var empty string
	r.lastGCError.Store(&empty)
}

// StorageStats implements taskapi.StorageStatsProvider for the monitor store
// adapter. The ratio lets the UI warn before a write fails with ErrQuota.
func (r *Runtime) StorageStats(ctx context.Context) (taskapi.StorageStats, error) {
	if r.historyFiles == nil {
		return taskapi.StorageStats{}, taskapi.ErrNotFound
	}
	used, err := r.historyFiles.Usage()
	if err != nil {
		return taskapi.StorageStats{}, err
	}
	stats := taskapi.StorageStats{UsedBytes: used, QuotaBytes: r.historyFiles.Quota()}
	if stats.QuotaBytes > 0 {
		stats.UsedRatio = float64(used) / float64(stats.QuotaBytes)
	}
	if r.files != nil && r.files.Quota() > 0 {
		mainUsed, usageErr := r.files.Usage()
		if usageErr != nil {
			return taskapi.StorageStats{}, usageErr
		}
		stats.MainStore = taskapi.MainStoreStats{UsedBytes: mainUsed, QuotaBytes: r.files.Quota(), UsedRatio: float64(mainUsed) / float64(r.files.Quota())}
	}
	if report := r.lastGC.Load(); report != nil {
		stats.LastGC = &taskapi.StorageGCInfo{
			Receipts: report.Receipts, ReachableObjects: report.ReachableObjects,
			OrphanObjects: report.OrphanObjects, OrphanBytes: report.OrphanBytes,
			ReclaimedBytes: report.ReclaimedBytes, PendingDeleted: report.PendingDeleted,
			DurationMS: report.DurationMS,
		}
	}
	if code := r.lastGCError.Load(); code != nil && *code != "" {
		stats.LastGCCode = *code
	}
	return stats, nil
}
