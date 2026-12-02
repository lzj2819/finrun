package runtimeapp

import (
	"errors"
	"finrun/internal/taskapi"
	"finrun/internal/taskstore"
	"testing"
)

func TestPostgresHistoryMonitorDetailQualifiesJoinedBaselineColumns(t *testing.T) {
	ctx, r, _ := regressionRuntime(t)
	r.cfg.HistoryEnabled = true
	id := "hm_" + r.cfg.Deployment
	config, hash := taskstore.HistoryMonitorConfig()
	if _, err := r.pool.Exec(ctx, `INSERT INTO app.history_monitors(id,deployment,owner_id,market,code,exchange,security_id,config,config_hash) VALUES($1,$2,'alice','US','AAPL','NASDAQ','controlled',$3::jsonb,$4)`, id, r.cfg.Deployment, string(config), hash); err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() {
		_, _ = r.pool.Exec(ctx, `DELETE FROM app.history_monitors WHERE id=$1 AND deployment=$2`, id, r.cfg.Deployment)
	})
	store := controlStore{apiStore: apiStore{tasks: r.tasks, files: r.files}, runtime: r}
	if _, err := store.GetHistoryMonitor(ctx, "alice", id); err != nil {
		t.Fatal("joined baseline detail failed", err)
	}
	if _, err := store.GetHistoryMonitor(ctx, "bob", id); !errors.Is(err, taskapi.ErrNotFound) {
		t.Fatal("cross-owner monitor read", err)
	}
}
