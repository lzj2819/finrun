package main

import (
	"context"
	"errors"
	"finrun/internal/artifacts"
	"finrun/internal/runtimeapp"
	"finrun/internal/sandbox"
	"finrun/internal/taskstore"
	"finrun/internal/worker"
	"fmt"
	"github.com/jackc/pgx/v5/pgxpool"
	"github.com/moby/moby/client"
	"net"
	"net/http"
	"os"
	"os/signal"
	"strconv"
	"syscall"
	"time"
)

func main() {
	if e := run(); e != nil {
		fmt.Fprintln(os.Stderr, "runtime stopped:", e)
		os.Exit(1)
	}
}
func value(k, d string) string {
	if v := os.Getenv(k); v != "" {
		return v
	}
	return d
}
func run() error {
	ctx, stop := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
	defer stop()
	pool, e := pgxpool.New(ctx, os.Getenv("FINRUN_DATABASE_URL"))
	if e != nil {
		return errors.New("invalid database configuration")
	}
	defer pool.Close()
	if e = pool.Ping(ctx); e != nil {
		return errors.New("database unavailable")
	}
	deployment := value("FINRUN_DEPLOYMENT", "local")
	tasks, e := taskstore.New(pool, deployment)
	if e != nil {
		return e
	}
	if e = tasks.Migrate(ctx); e != nil {
		return errors.New("task migration failed")
	}
	quotaText := value("FINRUN_ARTIFACTS_QUOTA_BYTES", "2147483648")
	quota, e := strconv.ParseInt(quotaText, 10, 64)
	if e != nil || quota <= 0 {
		return errors.New("invalid artifact quota configuration")
	}
	files, e := artifacts.NewWithQuota(value("FINRUN_ARTIFACTS", "artifacts/runtime"), quota)
	if e != nil {
		return e
	}
	opts := []client.Opt{client.FromEnv}
	if h := os.Getenv("FINRUN_DOCKER_HOST"); h != "" {
		opts = append(opts, client.WithHost(h))
	}
	engine, e := client.New(opts...)
	if e != nil {
		return errors.New("Docker configuration unavailable")
	}
	defer engine.Close()
	tools, e := sandbox.New(engine, os.Getenv("FINRUN_TOOL_IMAGE"))
	if e != nil {
		return e
	}
	agentEnabled := os.Getenv("FINRUN_AGENT_ENABLED") == "1"
	workers, e := worker.New(engine, worker.Config{Image: os.Getenv("FINRUN_WORKER_IMAGE"), DeploymentID: deployment, NetworkMode: value("FINRUN_WORKER_NETWORK", "bridge"), AgentEnabled: agentEnabled})
	if e != nil {
		return e
	}
	bind := value("FINRUN_BIND", "127.0.0.1:8080")
	listener, e := net.Listen("tcp", bind)
	if e != nil {
		return e
	}
	defer listener.Close()
	cfg := runtimeapp.Config{Deployment: deployment, WorkerImage: os.Getenv("FINRUN_WORKER_IMAGE"), WorkerURL: value("FINRUN_WORKER_URL", "http://host.docker.internal:8080"), DataURL: value("FINRUN_DATA_URL", "http://127.0.0.1:8090"), DataToken: os.Getenv("FINRUN_DATA_TOKEN"), SampleFile: value("FINRUN_SAMPLE_FILE", "contracts/fixtures/tool_metrics_sample.json"), Origin: value("FINRUN_ORIGIN", "http://127.0.0.1:8080")}
	cfg.AgentEnabled = agentEnabled
	cfg.HistoryEnabled = os.Getenv("FINRUN_HISTORY_ENABLED") == "1"
	cfg.ResearchV2Enabled = os.Getenv("FINRUN_RESEARCH_V2_ENABLED") == "1"
	cfg.ResearchV28Enabled = os.Getenv("FINRUN_RESEARCH_V28_ENABLED") == "1"
	cfg.InvestigationEnabled = os.Getenv("FINRUN_INVESTIGATION_ENABLED") == "1"
	cfg.InvestigationEvidenceDir = os.Getenv("FINRUN_INVESTIGATION_EVIDENCE_DIR")
	cfg.InvestigationPreparationDir = os.Getenv("FINRUN_INVESTIGATION_PREPARATION_DIR")
	cfg.ResearchV28ProductionApproved = os.Getenv("FINRUN_RESEARCH_V28_PRODUCTION_APPROVED") == "1"
	cfg.ResearchV27Enabled = os.Getenv("FINRUN_RESEARCH_V27_ENABLED") == "1"
	cfg.ResearchV27ProductionApproved = os.Getenv("FINRUN_RESEARCH_V27_PRODUCTION_APPROVED") == "1"
	cfg.ResearchV26Enabled = os.Getenv("FINRUN_RESEARCH_V26_ENABLED") == "1"
	cfg.ResearchV25Enabled = os.Getenv("FINRUN_RESEARCH_V25_ENABLED") == "1"
	cfg.ResearchV24Enabled = os.Getenv("FINRUN_RESEARCH_V24_ENABLED") == "1"
	cfg.ResearchV23Enabled = os.Getenv("FINRUN_RESEARCH_V23_ENABLED") == "1"
	cfg.ResearchV22Enabled = os.Getenv("FINRUN_RESEARCH_V22_ENABLED") == "1"
	cfg.ResearchV21Enabled = os.Getenv("FINRUN_RESEARCH_V21_ENABLED") == "1"
	cfg.HistoryLiveValidation = os.Getenv("FINRUN_HISTORY_LIVE_VALIDATION") == "1"
	cfg.HistoryWorkerImage = os.Getenv("FINRUN_HISTORY_WORKER_IMAGE")
	cfg.ToolImage = os.Getenv("FINRUN_TOOL_IMAGE")
	cfg.ModelMode = value("FINRUN_MODEL_MODE", "live")
	if cfg.ModelMode != "live" && cfg.ModelMode != "mock" {
		return errors.New("invalid model mode")
	}
	cfg.ModelKey = os.Getenv("DEEPSEEK_API_KEY")
	cfg.ModelName = value("DEEPSEEK_MODEL", "deepseek-flash")
	cfg.ModelGatewayEnabled = os.Getenv("FINRUN_MODEL_GATEWAY") == "1"
	cfg.ModelGatewayURL = os.Getenv("FINRUN_MODEL_GATEWAY_URL")
	cfg.ReviewerModel = os.Getenv("FINRUN_REVIEWER_MODEL")
	cfg.CheckpointDSN = os.Getenv("FINRUN_CHECKPOINT_DSN")
	cfg.ModelProxy = os.Getenv("FINRUN_MODEL_PROXY")
	cfg.SampleVariant = os.Getenv("FINRUN_SAMPLE_VARIANT")
	cfg.MonitorEnabled = os.Getenv("FINRUN_MONITOR_ENABLED") == "1"
	cfg.MonitorSampleFile = value("FINRUN_MONITOR_SAMPLE_FILE", "/opt/finrun/contracts/fixtures/monitor_sample_versions.json")
	cfg.MonitorSampleCaseFile = os.Getenv("FINRUN_MONITOR_SAMPLE_CASE_FILE")
	app, e := runtimeapp.New(cfg, pool, tasks, files, workers, tools)
	if e != nil {
		return e
	}
	handler, e := app.Handler(ctx)
	if e != nil {
		return e
	}
	server := &http.Server{Handler: handler, ReadHeaderTimeout: 3 * time.Second, ReadTimeout: 5 * time.Second, IdleTimeout: 15 * time.Second, MaxHeaderBytes: 16384}
	errorsCh := make(chan error, 2)
	go func() { errorsCh <- server.Serve(listener) }()
	go func() { errorsCh <- app.Run(ctx) }()
	select {
	case <-ctx.Done():
		e = ctx.Err()
	case e = <-errorsCh:
		stop()
	}
	shutdown, finish := context.WithTimeout(context.Background(), 20*time.Second)
	defer finish()
	_ = server.Shutdown(shutdown)
	if errors.Is(e, context.Canceled) || errors.Is(e, http.ErrServerClosed) {
		return nil
	}
	return e
}
