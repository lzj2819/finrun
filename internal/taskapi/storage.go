package taskapi

import (
	"context"
	"net/http"
)

// StorageStats exposes deployment-wide artifact quota telemetry. Byte totals
// carry no owner content, so any authenticated session may read them.
type StorageStats struct {
	UsedBytes  int64          `json:"artifact_bytes_total"`
	QuotaBytes int64          `json:"quota_bytes"`
	UsedRatio  float64        `json:"quota_used_ratio"`
	LastGC     *StorageGCInfo `json:"last_gc,omitempty"`
	LastGCCode string         `json:"last_gc_error,omitempty"`
	// MainStore covers the primary artifact store (report candidates,
	// snapshots, legacy receipts). Ratios above let clients warn on either.
	MainStore MainStoreStats `json:"main_store"`
}

type MainStoreStats struct {
	UsedBytes  int64   `json:"artifact_bytes_total"`
	QuotaBytes int64   `json:"quota_bytes"`
	UsedRatio  float64 `json:"quota_used_ratio"`
}

// StorageGCInfo is the last completed garbage-collection pass.
type StorageGCInfo struct {
	Receipts         int   `json:"receipts"`
	ReachableObjects int   `json:"reachable_objects"`
	OrphanObjects    int   `json:"orphan_objects"`
	OrphanBytes      int64 `json:"orphan_bytes"`
	ReclaimedBytes   int64 `json:"orphan_bytes_reclaimed"`
	PendingDeleted   int   `json:"pending_files_deleted"`
	DurationMS       int64 `json:"duration_ms"`
	DryRun           bool  `json:"dry_run"`
}

// StorageStatsProvider is implemented by runtime adapters that own the
// history artifact store. Stores without one simply leave the route absent.
type StorageStatsProvider interface {
	StorageStats(ctx context.Context) (StorageStats, error)
}

func (s *server) storage(w http.ResponseWriter, r *http.Request, _ Session) {
	provider, ok := s.store.(StorageStatsProvider)
	if !ok {
		fail(w, http.StatusNotFound, "storage_unavailable")
		return
	}
	stats, err := provider.StorageStats(r.Context())
	if err != nil {
		fail(w, http.StatusServiceUnavailable, "storage_unavailable")
		return
	}
	writeJSON(w, http.StatusOK, stats)
}
