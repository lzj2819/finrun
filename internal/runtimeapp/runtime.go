// Package runtimeapp coordinates durable state with independently confirmed
// data/Worker/tool lifetimes. It never treats a candidate as a published report.
package runtimeapp

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net/http"
	"os"
	"strconv"
	"strings"
	"sync"
	"sync/atomic"
	"time"

	"finrun/internal/artifacts"
	"finrun/internal/dataapi"
	"finrun/internal/sandbox"
	"finrun/internal/snapshot"
	"finrun/internal/taskapi"
	"finrun/internal/taskstore"
	"finrun/internal/worker"
	"github.com/jackc/pgx/v5/pgxpool"
)

type Config struct {
	ResearchV28Enabled            bool
	InvestigationEnabled          bool
	InvestigationEvidenceDir      string
	InvestigationPreparationDir   string
	ResearchV28LiveApproval       string
	ResearchV28ProductionApproved bool
	ResearchV27LiveApproval       string
	ResearchV27ProductionApproved bool
	ResearchV26LiveApproval       string
	ResearchV27Enabled            bool
	ResearchV26Enabled            bool
	HistoryEnabled                bool
	ResearchV2Enabled             bool
	ResearchV25Enabled            bool
	ResearchV24Enabled            bool
	ResearchV23Enabled            bool
	ResearchV22Enabled            bool
	ResearchV21Enabled            bool
	ResearchV21LiveApproval       string
	ResearchV22LiveApproval       string
	ResearchV23LiveApproval       string
	ResearchV25LiveApproval       string
	ResearchV24LiveApproval       string
	HistoryLiveValidation         bool
	HistoryWorkerImage            string
	// UserAToken 和 UserBToken 仅为旧测试配置保留的兼容字段，运行时会忽略。
	Deployment, WorkerURL, DataURL, DataToken, WorkerImage, SampleFile, Origin, UserAToken, UserBToken string
	AgentEnabled                                                                                       bool
	SampleVariant                                                                                      string
	ModelKey, ModelName, CheckpointDSN, ModelProxy                                                     string
	ModelGatewayEnabled                                                                                bool
	ModelGatewayURL                                                                                    string
	ReviewerModel                                                                                      string
	ToolImage                                                                                          string
	ModelMode                                                                                          string
	MonitorEnabled                                                                                     bool
	MonitorSampleFile, MonitorSampleCaseFile                                                           string
}
type activeAttempt struct {
	a                 taskstore.Attempt
	ctx               context.Context
	cancel            context.CancelFunc
	mu                sync.Mutex
	stepError         bool
	failureCode       string
	stepID, stepToken string
}
type Runtime struct {
	researchSummaries researchSummaryCache
	historyFiles      *artifacts.HistoryStore
	historyWorkers    *worker.Manager
	cfg               Config
	pool              *pgxpool.Pool
	tasks             *taskstore.Store
	files             *artifacts.Store
	workers           *worker.Manager
	tools             *sandbox.Manager
	mu                sync.Mutex
	controlCheckMu    sync.Mutex
	lastGC            atomic.Pointer[artifacts.GCReport]
	lastGCError       atomic.Pointer[string]
	execAvailable     bool
	execError         string
	modelTokens       map[string]modelGatewaySession
	active            *activeAttempt
	ready             bool
	wg                sync.WaitGroup
	fatal             chan error
}

func (r *Runtime) setExecutionState(available bool, message string) {
	r.mu.Lock()
	r.execAvailable, r.execError = available, message
	r.mu.Unlock()
}

func New(cfg Config, pool *pgxpool.Pool, tasks *taskstore.Store, files *artifacts.Store, workers *worker.Manager, tools *sandbox.Manager) (*Runtime, error) {
	if cfg.Deployment == "" || cfg.WorkerURL == "" || cfg.WorkerImage == "" {
		return nil, errors.New("missing runtime configuration")
	}
	result := &Runtime{cfg: cfg, pool: pool, tasks: tasks, files: files, workers: workers, tools: tools, fatal: make(chan error, 1)}
	if files != nil {
		var err error
		result.historyFiles, err = files.History()
		if err != nil {
			return nil, err
		}
	}
	if workers != nil && cfg.HistoryWorkerImage != "" {
		var err error
		result.historyWorkers, err = workers.WithImage(cfg.HistoryWorkerImage)
		if err != nil {
			return nil, err
		}
		if tools != nil {
			result.tools, err = tools.WithHistory(cfg.HistoryWorkerImage)
			if err != nil {
				return nil, err
			}
		}
	}
	if cfg.HistoryEnabled && (files == nil || workers == nil || tasks == nil || pool == nil) {
		return nil, errors.New("missing history runtime dependencies")
	}
	return result, nil
}
func (r *Runtime) Handler(ctx context.Context) (http.Handler, error) {
	if e := r.migrateReceipts(ctx); e != nil {
		return nil, e
	}
	sessions := taskapi.NewPGSessionRepository(r.pool)
	if e := sessions.Migrate(ctx); e != nil {
		return nil, e
	}
	api, e := taskapi.New(taskapi.Config{HistoryPrimary: r.cfg.HistoryEnabled, AllowedOrigin: r.cfg.Origin}, monitorStore{controlStore{apiStore{r.tasks, r.files}, r}}, sessions)
	if e != nil {
		return nil, e
	}
	mux := http.NewServeMux()
	mux.Handle("/v1/", http.HandlerFunc(func(w http.ResponseWriter, q *http.Request) {
		r.mu.Lock()
		ready := r.ready
		r.mu.Unlock()
		if q.Method == http.MethodPost && q.URL.Path == "/v1/runs" && !ready {
			http.Error(w, "RUNTIME_NOT_READY", 503)
			return
		}
		if r.cfg.HistoryLiveValidation && r.modelMode() == "live" && q.Method != http.MethodGet && q.Method != http.MethodHead && (strings.HasPrefix(q.URL.Path, "/v1/runs") || strings.HasPrefix(q.URL.Path, "/v1/monitors") || strings.HasPrefix(q.URL.Path, "/v1/history/monitors")) {
			http.Error(w, "LIVE_VALIDATION_LOCKED", 503)
			return
		}
		api.ServeHTTP(w, q)
	}))
	mux.HandleFunc("GET /healthz", func(w http.ResponseWriter, q *http.Request) {
		r.mu.Lock()
		ready := r.ready
		execAvailable := r.execAvailable
		execError := r.execError
		r.mu.Unlock()
		if !ready {
			w.WriteHeader(503)
		}
		stage := "S3"
		if r.cfg.AgentEnabled {
			stage = "S5"
		}
		if r.cfg.MonitorEnabled {
			stage = "S7"
		}
		backend := "available"
		if !execAvailable {
			backend = "unavailable"
		}
		body := map[string]any{"ready": ready, "stage": stage, "execution_backend": backend}
		if execError != "" {
			body["execution_error"] = execError
		}
		writeJSON(w, body)
	})
	// The fixed data-only driver uses v1 callbacks even when legacy Agent is
	// enabled; step() rejects every incompatible pipeline before any effect.
	mux.HandleFunc("POST /internal/v1/attempts/{attempt}/steps/{step}", r.step)
	if r.cfg.ModelGatewayEnabled {
		mux.HandleFunc("POST /internal/v1/model/chat/completions", r.serveModelGateway)
	}
	if r.cfg.AgentEnabled {
		mux.HandleFunc("POST /internal/v2/attempts/{attempt}/actions/{action}", r.agentAction)
	}
	r.web(mux)
	return mux, nil
}
func writeJSON(w http.ResponseWriter, v any) {
	writeJSONWithin(w, v, 10*time.Second)
}

func writeJSONWithin(w http.ResponseWriter, v any, timeout time.Duration) {
	// Start the write clock after source/tool work. A disconnected Worker must
	// not hold its execution lock indefinitely while a large reply is flushed.
	_ = http.NewResponseController(w).SetWriteDeadline(time.Now().Add(timeout))
	w.Header().Set("Content-Type", "application/json")
	_ = json.NewEncoder(w).Encode(v)
}

// Run holds a dedicated session advisory lock for the controller lifetime.
func (r *Runtime) Run(ctx context.Context) error {
	controlCtx, stopController := context.WithCancel(ctx)
	defer stopController() // also covers failures before the controller lease is held
	ctx = controlCtx
	held, e := r.pool.Acquire(ctx)
	if e != nil {
		return e
	}
	defer held.Release()
	var locked bool
	if e = held.QueryRow(ctx, `SELECT pg_try_advisory_lock(hashtextextended($1,0))`, "finrun.controller."+r.cfg.Deployment).Scan(&locked); e != nil || !locked {
		return errors.New("another controller owns this deployment")
	}
	defer func() {
		c, cancel := context.WithTimeout(context.Background(), 3*time.Second)
		defer cancel()
		_, _ = held.Exec(c, `SELECT pg_advisory_unlock(hashtextextended($1,0))`, "finrun.controller."+r.cfg.Deployment)
	}()
	defer func() {
		stopController()
		r.wg.Wait() // each resource operation has its own bounded cleanup context
	}()
	// A failed startup reconcile degrades the runtime instead of killing the
	// process: HTTP keeps serving reads, new research submissions are rejected
	// (RUNTIME_NOT_READY) and a background loop retries reconciliation after
	// the container engine answers pings again. A lost database lease below
	// stays fatal.
	reconcileCtx, finishReconcile := context.WithTimeout(ctx, 30*time.Second)
	e = r.reconcile(reconcileCtx)
	finishReconcile()
	degraded := e != nil
	if degraded {
		r.setExecutionState(false, e.Error())
		fmt.Fprintf(os.Stderr, "runtime degraded: startup reconcile failed: %v\n", e)
	} else {
		_ = r.retryReceipts(ctx)
		// A clean startup must report the execution backend as available:
		// previously only the degraded-then-recovered loop set this flag, so
		// healthy runtimes reported "unavailable" forever (healthz-only lie).
		r.setExecutionState(true, "")
		r.mu.Lock()
		r.ready = true
		r.mu.Unlock()
	}
	defer func() { r.mu.Lock(); r.ready = false; r.mu.Unlock() }()
	if r.cfg.MonitorEnabled {
		r.wg.Add(1)
		go func() { defer r.wg.Done(); r.monitorLoop(ctx) }()
	}
	tick := time.NewTicker(200 * time.Millisecond)
	defer tick.Stop()
	nextReconnect := time.Now().Add(5 * time.Second)
	for {
		select {
		case <-ctx.Done():
			return ctx.Err()
		case fatalErr := <-r.fatal:
			return fatalErr
		case <-tick.C:
		}
		if degraded {
			if r.workers == nil || time.Now().Before(nextReconnect) {
				continue
			}
			nextReconnect = time.Now().Add(5 * time.Second)
			pingCtx, finishPing := context.WithTimeout(ctx, 3*time.Second)
			pingErr := r.workers.Ping(pingCtx)
			finishPing()
			if pingErr != nil {
				r.setExecutionState(false, pingErr.Error())
				continue
			}
			retryCtx, finishRetry := context.WithTimeout(ctx, 30*time.Second)
			reconcileErr := r.reconcile(retryCtx)
			finishRetry()
			if reconcileErr != nil {
				r.setExecutionState(false, reconcileErr.Error())
				continue
			}
			degraded = false
			r.setExecutionState(true, "")
			_ = r.retryReceipts(ctx)
			r.mu.Lock()
			r.ready = true
			r.mu.Unlock()
			fmt.Fprintln(os.Stderr, "runtime reconnected: execution backend available")
			continue
		}
		ping, cancel := context.WithTimeout(ctx, 2*time.Second)
		e = held.Conn().Ping(ping)
		cancel()
		if e != nil {
			return errors.New("controller database lease lost")
		}
		r.mu.Lock()
		currentActive := r.active
		busy := currentActive != nil
		r.mu.Unlock()
		if busy {
			// Persist the high-water mark while an attempt is active. The store
			// makes repeated/older intervals idempotent.
			accountCtx, finishAccount := context.WithTimeout(ctx, 2*time.Second)
			proof, inspectErr := r.workersForRun(currentActive.a.Run).Inspect(accountCtx, intent(currentActive.a))
			if inspectErr == nil && proof.Running {
				if accountErr := r.tasks.Account(accountCtx, currentActive.a.ID, currentActive.a.Token, time.Now().UTC()); errors.Is(accountErr, taskstore.ErrBudget) {
					currentActive.cancel()
				}
			}
			finishAccount()
			// A forced stop escalates a pending pause/cancel: cancel the
			// attempt context; execute() owns the single stop-and-remove and
			// the settle path marks in-flight model calls unknown.
			if forced, forceErr := r.tasks.Get(ctx, currentActive.a.Run.OwnerID, currentActive.a.RunID); forceErr == nil && forced.ForcedStopAt != nil {
				currentActive.cancel()
			}
			continue
		}
		_ = r.retryReceipts(ctx)
		a, e := r.tasks.Claim(ctx)
		if errors.Is(e, taskstore.ErrNoWork) {
			continue
		}
		if e != nil {
			return e
		}
		// The claimed run's own budget ceiling bounds this attempt, not the
		// legacy constant (pipelines carry per-kind profiles since v12).
		runCtx, stop := context.WithTimeout(ctx, time.Duration(a.Run.ActiveBudgetUS)*time.Microsecond)
		current := &activeAttempt{a: a, ctx: runCtx, cancel: stop}
		r.mu.Lock()
		r.active = current
		r.mu.Unlock()
		r.wg.Add(1)
		go r.execute(current)
	}
}
func intent(a taskstore.Attempt) worker.Intent {
	i := worker.Intent{RunID: a.RunID, AttemptID: a.ID, Epoch: a.Epoch}
	if a.Run.InputContract == taskstore.HistoryContract {
		i.PipelineKind = a.Run.PipelineKind
		if a.Run.Quick() {
			i.PipelineKind = "history_check"
		}
	}
	return i
}
func (r *Runtime) execute(x *activeAttempt) {
	defer r.wg.Done()
	settled := false
	defer func() {
		if !settled {
			r.mu.Lock()
			r.ready = false
			r.mu.Unlock()
			select {
			case r.fatal <- errors.New("attempt cleanup or ledger outcome UNKNOWN; slot retained"):
			default:
			}
		}
	}()
	defer x.cancel()
	defer func() { r.mu.Lock(); r.active = nil; r.mu.Unlock() }()
	a := x.a
	if investigationRun(a.Run) && !r.cfg.InvestigationEnabled {
		c, done := context.WithTimeout(context.Background(), 4*time.Second)
		defer done()
		proof := taskstore.ExitProof{WorkerExited: true, WorkerRemoved: true, ExitedAt: time.Now().UTC(), ExitCode: 1, ErrorCode: "INVESTIGATION_CANARY_DISABLED"}
		settled = r.tasks.FinishAttempt(c, a.ID, a.Token, proof, "failed") == nil
		return
	}
	i := intent(a)
	// Default-off, independently approved validation only. The isolated runner
	// verifies the immutable approval/review before supplying this binding.
	if r.modelMode() == "live" && ((r.versionsForRun(a.Run).WorkflowVersion == research28Workflow && !r.research28LiveAllowed()) || (r.versionsForRun(a.Run).WorkflowVersion == research27Workflow && !r.research27LiveAllowed()) || (r.versionsForRun(a.Run).WorkflowVersion == research26Workflow && (!r.cfg.HistoryLiveValidation || r.cfg.ResearchV26LiveApproval != taskstore.Research26LiveApproval)) || (r.versionsForRun(a.Run).WorkflowVersion == research25Workflow && (!r.cfg.HistoryLiveValidation || r.cfg.ResearchV25LiveApproval != taskstore.Research25LiveApproval)) || (r.versionsForRun(a.Run).WorkflowVersion == research24Workflow && (!r.cfg.HistoryLiveValidation || r.cfg.ResearchV24LiveApproval != taskstore.Research24LiveApproval)) || (r.versionsForRun(a.Run).WorkflowVersion == research23Workflow && (!r.cfg.HistoryLiveValidation || r.cfg.ResearchV23LiveApproval != taskstore.Research23LiveApproval)) || (r.versionsForRun(a.Run).WorkflowVersion == research22Workflow && (!r.cfg.HistoryLiveValidation || r.cfg.ResearchV22LiveApproval != taskstore.Research22LiveApproval)) ||
		(r.versionsForRun(a.Run).WorkflowVersion == research21Workflow && (!r.cfg.HistoryLiveValidation || r.cfg.ResearchV21LiveApproval != taskstore.Research21LiveApproval))) {
		c, done := context.WithTimeout(context.Background(), 4*time.Second)
		defer done()
		proof := taskstore.ExitProof{WorkerExited: true, WorkerRemoved: true, ExitedAt: time.Now().UTC(), ExitCode: 1, ErrorCode: "RESEARCH_LIVE_APPROVAL_REQUIRED"}
		settled = r.tasks.FinishAttempt(c, a.ID, a.Token, proof, "failed") == nil
		return
	}
	if r.cfg.HistoryLiveValidation && r.modelMode() == "live" && a.Run.PipelineKind == "history_research" {
		reserve := r.tasks.ReserveHistoryValidationRun
		if r.versionsForRun(a.Run).WorkflowVersion == research28Workflow {
			reserve = r.tasks.ReserveResearch28ValidationRun
			if r.cfg.ResearchV28LiveApproval == taskstore.Research28RecoveryLiveApproval {
				reserve = r.tasks.ReserveResearch28RecoveryValidationRun
			}
			if r.cfg.ResearchV28LiveApproval == taskstore.Research28Reading3LiveApproval {
				reserve = r.tasks.ReserveResearch28Reading3ValidationRun
			}
		}
		if r.versionsForRun(a.Run).WorkflowVersion == researchWorkflow {
			reserve = r.tasks.ReserveResearchValidationRun
		}
		if r.versionsForRun(a.Run).WorkflowVersion == research21Workflow {
			reserve = r.tasks.ReserveResearch21ValidationRun
		}
		if r.versionsForRun(a.Run).WorkflowVersion == research22Workflow {
			reserve = r.tasks.ReserveResearch22ValidationRun
		}
		if r.versionsForRun(a.Run).WorkflowVersion == research23Workflow {
			reserve = r.tasks.ReserveResearch23ValidationRun
		}
		if r.versionsForRun(a.Run).WorkflowVersion == research24Workflow {
			reserve = r.tasks.ReserveResearch24ValidationRun
		}
		if r.versionsForRun(a.Run).WorkflowVersion == research25Workflow {
			reserve = r.tasks.ReserveResearch25ValidationRun
		}
		if r.versionsForRun(a.Run).WorkflowVersion == research26Workflow {
			reserve = r.tasks.ReserveResearch26ValidationRun
		}
		if r.versionsForRun(a.Run).WorkflowVersion == research27Workflow {
			reserve = r.tasks.ReserveResearch27ValidationRun
		}
		if err := reserve(x.ctx, a.ID, a.Token); err != nil {
			c, done := context.WithTimeout(context.Background(), 4*time.Second)
			defer done()
			proof := taskstore.ExitProof{WorkerExited: true, WorkerRemoved: true, ExitedAt: time.Now().UTC(), ExitCode: 1, ErrorCode: "HISTORY_LIVE_VALIDATION_LIMIT"}
			settled = r.tasks.FinishAttempt(c, a.ID, a.Token, proof, "failed") == nil
			return
		}
	}
	if r.cfg.AgentEnabled || a.Run.InputContract == taskstore.HistoryContract {
		if e := r.tasks.PinVersions(x.ctx, a.ID, a.Token, r.versionsForRun(a.Run)); e != nil {
			c, cancel := context.WithTimeout(context.Background(), 4*time.Second)
			target := "failed"
			proof := taskstore.ExitProof{WorkerExited: true, WorkerRemoved: true, ExitedAt: time.Now().UTC(), ExitCode: 1, ErrorCode: "RUN_VERSION_MISMATCH"}
			if latest, readErr := r.tasks.Get(c, a.Run.OwnerID, a.RunID); readErr == nil && latest.ControlIntent == "pause" {
				target = "paused"
				proof.ExitCode = 0
				proof.ErrorCode = ""
			}
			settled = r.tasks.FinishAttempt(c, a.ID, a.Token, proof, target) == nil
			cancel()
			return
		}
		a.Run.VersionPins = r.versionsForRun(a.Run)
	}
	manager := r.workersForRun(a.Run)
	if e := r.tasks.PrepareWorker(x.ctx, a.ID, a.Token, worker.Name(i), r.imageForRun(a.Run)); e != nil {
		return
	}
	// Hold callbacks until Docker identity and the active execution interval are
	// durably recorded. A fast Worker can POST before Start returns.
	x.mu.Lock()
	boot := worker.Bootstrap{ProtocolVersion: 1, RunID: a.RunID, AttemptID: a.ID, Epoch: a.Epoch, AttemptToken: a.Token, GoURL: r.cfg.WorkerURL}
	if a.Run.PipelineKind == "history_view" || a.Run.PipelineKind == "history_check" {
		boot.ProtocolVersion = 3
		if a.Run.Observation() {
			boot.ProtocolVersion = 5
		}
	} else if r.cfg.AgentEnabled {
		boot.ProtocolVersion = 2
		var gatewayTokenURL string
		boot.ModelKey, gatewayTokenURL = r.modelBootstrapCredential(a)
		if gatewayTokenURL != "" {
			boot.ModelGatewayURL = gatewayTokenURL
			defer r.revokeModelToken(boot.ModelKey)
		}
		boot.ModelName = r.cfg.ModelName
		boot.ReviewerModel = r.cfg.ReviewerModel
		boot.CheckpointDSN = r.cfg.CheckpointDSN
		boot.ModelProxy = r.cfg.ModelProxy
		if a.Run.PipelineKind == "history_research" {
			boot.ProtocolVersion = 4
			if investigationRun(a.Run) {
				boot.ProtocolVersion = 15
				if r.modelMode() == "live" {
					boot.LiveApproval = "investigation-canary-production"
				}
			}
			if researchRun(a.Run) {
				boot.ProtocolVersion = 6
				if research21Run(a.Run) {
					boot.ProtocolVersion = 7
				}
				if research22Run(a.Run) {
					boot.ProtocolVersion = 8
				}
				if research24Run(a.Run) {
					boot.ProtocolVersion = 10
				}
				if research25Run(a.Run) {
					boot.ProtocolVersion = 11
				}
				if research26Run(a.Run) {
					boot.ProtocolVersion = 12
				}
				if research28Run(a.Run) {
					boot.ProtocolVersion = 14
					if r.modelMode() == "live" {
						boot.LiveApproval = "research28-production"
						if r.cfg.HistoryLiveValidation {
							boot.LiveApproval = taskstore.Research28LiveValidationScope
							if r.cfg.ResearchV28LiveApproval == taskstore.Research28RecoveryLiveApproval {
								boot.LiveApproval = taskstore.Research28RecoveryLiveValidationScope
							}
							if r.cfg.ResearchV28LiveApproval == taskstore.Research28Reading3LiveApproval {
								boot.LiveApproval = taskstore.Research28Reading3LiveValidationScope
							}
						}
					}
				}
				if research27Run(a.Run) {
					boot.ProtocolVersion = 13
				}
				if research23Run(a.Run) {
					boot.ProtocolVersion = 9
				}
			}
			boot.ModelMode = r.modelMode()
		}
	}
	session, startErr := manager.Start(x.ctx, i, boot)
	var waited worker.Evidence
	if session != nil {
		evidence := session.Evidence()
		waited = evidence
		if evidence.ContainerID != "" {
			c, cancel := context.WithTimeout(context.Background(), 4*time.Second)
			if confirmErr := r.tasks.ConfirmWorker(c, a.ID, a.Token, evidence.ContainerID); confirmErr != nil {
				startErr = confirmErr
			}
			cancel()
		}
	}
	if startErr == nil {
		started, parseErr := time.Parse(time.RFC3339Nano, waited.StartedAt)
		if parseErr != nil || started.IsZero() {
			started = time.Now().UTC()
		}
		startErr = r.tasks.StartAttempt(x.ctx, a.ID, a.Token, started)
		if startErr == nil && r.cfg.AgentEnabled && a.Run.PipelineKind != "history_view" && a.Run.PipelineKind != "history_check" {
			startErr = r.adoptCompletedCheckpoint(x.ctx, a)
		}
	}
	x.mu.Unlock()
	if startErr == nil {
		waited, startErr = session.Wait(x.ctx)
	}
	x.cancel() // prevent orphaned callback work, then wait for its bounded cleanup
	x.mu.Lock()
	defer x.mu.Unlock()
	cleanup, cleanupErr := manager.StopAndRemove(context.Background(), i)
	// A lost creation result cannot be converted to exit evidence by one 404.
	if waited.CreationOutcomeUnknown || cleanup.CreationOutcomeUnknown || !cleanup.ExitConfirmed || !cleanup.CleanupComplete || cleanupErr != nil {
		return
	}
	if cleanup.ContainerID != "" {
		confirmCtx, finishConfirm := context.WithTimeout(context.Background(), 3*time.Second)
		_ = r.tasks.ConfirmWorker(confirmCtx, a.ID, a.Token, cleanup.ContainerID)
		finishConfirm()
	}
	code := 0
	if cleanup.ExitCode != nil {
		code = *cleanup.ExitCode
	}
	finish := time.Now().UTC()
	if t, e := time.Parse(time.RFC3339Nano, cleanup.FinishedAt); e == nil && !t.IsZero() {
		finish = t
	}
	target := "checkpoint_ready"
	errorCode := ""
	if startErr != nil || x.stepError || code != 0 {
		target = "failed"
		errorCode = "WORKER_EXECUTION_FAILED"
		for _, line := range strings.Split(waited.Stderr, "\n") {
			var diagnostic struct {
				Code string `json:"error_code"`
			}
			if json.Unmarshal([]byte(line), &diagnostic) == nil && agentID.MatchString(diagnostic.Code) {
				errorCode = diagnostic.Code
			}
		}
		if x.failureCode != "" {
			errorCode = x.failureCode
		}
	}
	proof := taskstore.ExitProof{ContainerID: cleanup.ContainerID, WorkerExited: true, WorkerRemoved: true, ExitedAt: finish, ExitCode: code, ErrorCode: errorCode}
	c, cancel := context.WithTimeout(context.Background(), 40*time.Second)
	defer cancel()
	if errorCode == "RESEARCH_REVIEW_STOPPED" && a.Run.PipelineKind == "history_research" {
		r.projectReviewBlocked(c, a)
	}
	raw, _ := json.Marshal(map[string]any{"worker_wait": waited, "cleanup": cleanup})
	_, _ = r.save(c, a, raw, "worker_exit")
	var finishErr error
	finishErr = r.finishControlled(c, a, proof, target, waited.Stdout)
	if finishErr == nil {
		settled = true
	} else if r.cfg.AgentEnabled && errors.Is(finishErr, taskstore.ErrBudget) {
		proof.ErrorCode = "ACTIVE_TIME_BUDGET"
		if r.tasks.FinishAttempt(c, a.ID, a.Token, proof, "failed") == nil {
			settled = true
		}
	}
}

func (r *Runtime) step(w http.ResponseWriter, q *http.Request) {
	id := q.PathValue("attempt")
	token := strings.TrimPrefix(q.Header.Get("Authorization"), "Bearer ")
	epoch, e := strconv.ParseInt(q.Header.Get("X-FinRun-Epoch"), 10, 64)
	r.mu.Lock()
	x := r.active
	r.mu.Unlock()
	if e != nil || x == nil || x.a.ID != id || x.a.Epoch != epoch {
		fmt.Fprintln(os.Stderr, "internal step rejected: ATTEMPT_NOT_CURRENT")
		http.Error(w, "ATTEMPT_NOT_CURRENT", 401)
		return
	}
	x.mu.Lock()
	defer x.mu.Unlock()
	a, e := r.tasks.Authorize(x.ctx, id, token)
	if e != nil || a.Epoch != epoch || x.ctx.Err() != nil {
		fmt.Fprintf(os.Stderr, "internal step rejected: ATTEMPT_NOT_AUTHORIZED (%T)\n", e)
		http.Error(w, "ATTEMPT_NOT_AUTHORIZED", 401)
		return
	}
	// Authorize reads only a hash from PostgreSQL. Reattach the validated
	// credential solely to this in-memory callback execution context.
	a.Token = token
	if (r.cfg.AgentEnabled && a.Run.PipelineKind != "history_view" && a.Run.PipelineKind != "history_check") || (a.Run.PipelineKind == "history_view" && !a.Run.Quick() && q.PathValue("step") != "fetch") || (a.Run.Observation() && q.PathValue("step") != "fetch" && q.PathValue("step") != "metrics") {
		x.stepError = true
		http.Error(w, "DRIVER_PIPELINE_MISMATCH", http.StatusForbidden)
		return
	}
	body := http.MaxBytesReader(w, q.Body, 8192)
	defer body.Close()
	raw, readErr := io.ReadAll(body)
	if readErr != nil {
		http.Error(w, "INVALID_INPUT", 400)
		return
	}
	obj, e := snapshot.DecodeObject(raw)
	if e != nil {
		http.Error(w, "INVALID_INPUT", 400)
		return
	}
	var result any
	switch q.PathValue("step") {
	case "fetch":
		if len(obj) != 0 {
			e = errors.New("unexpected fetch arguments")
		} else {
			result, e = r.fetch(x, a)
		}
	case "metrics":
		if len(obj) != 0 {
			e = errors.New("unexpected tool arguments")
		} else {
			if a.Run.Observation() {
				var ref string
				ref, _, e = r.runAgentTool(x, a, "history_observation", "history_observation", nil)
				result = map[string]string{"metrics_ref": ref}
			} else {
				result, e = r.metrics(x, a)
			}
		}
	case "candidate":
		result, e = r.candidate(x, a, obj)
	default:
		http.NotFound(w, q)
		return
	}
	if e != nil {
		x.stepError = true
		fmt.Fprintf(os.Stderr, "internal step failure: %s (%T)\n", q.PathValue("step"), e)
		var code codedFailure
		if errors.As(e, &code) {
			x.failureCode = string(code)
		} else if errors.Is(e, artifacts.ErrQuota) {
			x.failureCode = "HISTORY_STORAGE_FULL"
		}
		http.Error(w, "STEP_FAILED", 502)
		return
	}
	writeJSON(w, result)
}
func (r *Runtime) save(c context.Context, a taskstore.Attempt, raw []byte, kind string) (artifacts.Ref, error) {
	ref, e := r.objectStore(a.Run).Put(raw)
	if e != nil {
		return ref, e
	}
	e = r.tasks.RegisterArtifacts(c, a.ID, a.Token, []taskstore.Artifact{{SHA256: ref.SHA256, Size: ref.Size, Kind: kind}})
	return ref, e
}
func (r *Runtime) load(c context.Context, a taskstore.Attempt, hash string) ([]byte, error) {
	ref, e := r.tasks.Artifact(c, a.Run.OwnerID, a.RunID, hash)
	if e != nil {
		return nil, e
	}
	return r.objectStore(a.Run).Get(artifacts.Ref{SHA256: ref.SHA256, Size: ref.Size})
}
func (r *Runtime) fetch(x *activeAttempt, a taskstore.Attempt) (any, error) {
	if a.Run.InputContract == taskstore.HistoryContract {
		return r.fetchHistory(x, a)
	}
	if a.Run.SnapshotRef != "" {
		return map[string]string{"snapshot_id": a.RunID, "snapshot_hash": a.Run.SnapshotRef}, nil
	}
	if a.Run.FrozenInputRef != "" {
		if a.Run.RetryOf != "" {
			return r.fetchRetryInput(x, a)
		}
		return r.fetchMonitorInput(x, a)
	}
	if a.Run.SourceMode == "sample" {
		raw, e := os.ReadFile(r.cfg.SampleFile)
		if e != nil {
			return nil, e
		}
		obj, e := snapshot.DecodeObject(raw)
		if e != nil {
			return nil, e
		}
		s := obj["snapshot"].(map[string]any)
		s["snapshot_id"] = a.RunID
		if r.cfg.AgentEnabled && r.cfg.SampleVariant != "" {
			fields := s["current"].(map[string]any)["fields"].(map[string]any)
			if r.cfg.SampleVariant == "cashflow" {
				fields["total_liabilities"].(map[string]any)["value_decimal"] = "400"
			} else if r.cfg.SampleVariant == "debt" {
				fields["operating_cash_flow"].(map[string]any)["value_decimal"] = "200"
			}
		}
		raw, e = snapshot.Canonical(s)
		if e != nil {
			return nil, e
		}
		ref, e := r.save(x.ctx, a, raw, "sample_snapshot")
		if e != nil {
			return nil, e
		}
		e = r.tasks.FreezeSnapshot(x.ctx, a.ID, a.Token, ref.SHA256)
		return map[string]string{"snapshot_id": a.RunID, "snapshot_hash": ref.SHA256}, e
	}
	client, e := dataapi.New(r.cfg.DataURL, r.cfg.DataToken)
	if e != nil {
		return nil, e
	}
	if e = client.Connect(x.ctx); e != nil {
		return nil, e
	}
	physical := "d_" + a.ID
	op, created, e := r.beginOperation(x, a, "fetch_bundle", physical, "data", snapshot.Digest([]byte(a.Run.CompanyCode+"|online")))
	if e != nil {
		return nil, e
	}
	if !created {
		return nil, errors.New("data operation is not safely repeatable")
	}
	if e = r.tasks.BindOperationInstance(x.ctx, a.ID, a.Token, op.ID, client.InstanceID()); e != nil {
		return nil, e
	}
	sourceCode := a.Run.CompanyCode
	if a.Run.ExchangeHint != "" {
		sourceCode += "." + a.Run.ExchangeHint
	}
	view, e := client.Begin(x.ctx, physical, sourceCode, a.RunID, 120)
	var rejected *dataapi.ServiceError
	if errors.As(e, &rejected) && rejected.ValidationRejected(client.InstanceID()) {
		// This is the first POST for a newly recorded physical intent. The exact
		// instance rejected it before create; a subsequent DELETE/404 would lose
		// that evidence and must not turn a proven non-dispatch into UNKNOWN.
		c, cancel := context.WithTimeout(context.Background(), 5*time.Second)
		defer cancel()
		raw, _ := json.Marshal(map[string]any{"code": rejected.Code, "http_status": rejected.Status, "service_instance_id": rejected.InstanceID, "execution_dispatched": false})
		ref, saveErr := r.save(c, a, raw, "data_admission_rejected")
		if saveErr != nil {
			return nil, saveErr
		}
		if failErr := r.tasks.FailOperation(c, a.ID, a.Token, op.ID, ref.SHA256, true); failErr != nil {
			return nil, failErr
		}
		return nil, e
	}
	if e == nil && !dataapi.Terminal(view) {
		view, e = client.Wait(x.ctx, physical)
	}
	c, cancel := context.WithTimeout(context.Background(), 12*time.Second)
	defer cancel()
	if e != nil {
		stopped, stopErr := client.Cancel(c, physical)
		if stopErr == nil && !dataapi.Terminal(stopped) {
			stopped, stopErr = client.Wait(c, physical)
		}
		var ref artifacts.Ref
		if len(stopped.Raw) > 0 {
			ref, _ = r.save(c, a, stopped.Raw, "data_stop")
		}
		_ = r.tasks.FailOperation(c, a.ID, a.Token, op.ID, ref.SHA256, stopErr == nil && dataapi.Terminal(stopped))
		if stopErr == nil && dataapi.Terminal(stopped) {
			if ref.SHA256 != "" && r.rememberReceipt(c, a, op.ID, stopped, ref) == nil {
				_ = r.deliverReceipt(c, client, op.ID, stopped)
			}
		}
		return nil, e
	}
	responseRef, e := r.save(c, a, view.Raw, "data_terminal")
	if e != nil {
		return nil, e
	}
	if e = r.rememberReceipt(c, a, op.ID, view, responseRef); e != nil {
		return nil, e
	}
	if view.Status != "completed" {
		_ = r.tasks.FailOperation(c, a.ID, a.Token, op.ID, responseRef.SHA256, true)
		_ = r.deliverReceipt(c, client, op.ID, view)
		var failure struct {
			Code string `json:"code"`
		}
		if json.Unmarshal(view.Error, &failure) == nil && stableFailure.MatchString(failure.Code) {
			return nil, codedFailure(failure.Code)
		}
		return nil, errors.New("source operation failed")
	}
	frozen, e := r.files.FreezeOnline(a.Run.OwnerID, a.RunID, view.Result)
	if e != nil {
		_ = r.tasks.FailOperation(c, a.ID, a.Token, op.ID, responseRef.SHA256, true)
		_ = r.deliverReceipt(c, client, op.ID, view)
		return nil, e
	}
	refs := []artifacts.Ref{frozen.Snapshot, frozen.Envelope, frozen.Receipt}
	for _, ref := range frozen.RawResponses {
		refs = append(refs, ref)
	}
	entries := []taskstore.Artifact{}
	for _, ref := range refs {
		entries = append(entries, taskstore.Artifact{SHA256: ref.SHA256, Size: ref.Size, Kind: "source_evidence"})
	}
	if e = r.tasks.RegisterArtifacts(c, a.ID, a.Token, entries); e != nil {
		return nil, e
	}
	if e = r.tasks.FreezeSnapshot(c, a.ID, a.Token, frozen.Snapshot.SHA256); e != nil {
		if errors.Is(e, taskstore.ErrControl) {
			if stopped := r.tasks.FailOperation(c, a.ID, a.Token, op.ID, responseRef.SHA256, true); stopped != nil {
				return nil, stopped
			}
			_ = r.deliverReceipt(c, client, op.ID, view)
		}
		return nil, e
	}
	if e = r.completeExitedOperation(c, a, op.ID, frozen.Snapshot.SHA256); e != nil {
		if errors.Is(e, taskstore.ErrControl) {
			_ = r.deliverReceipt(c, client, op.ID, view)
		}
		return nil, e
	}
	if e = r.deliverReceipt(c, client, op.ID, view); e != nil {
		return nil, e
	}
	return map[string]string{"snapshot_id": a.RunID, "snapshot_hash": frozen.InputHash}, nil
}
func (r *Runtime) metrics(x *activeAttempt, a taskstore.Attempt) (any, error) {
	if a.Run.SnapshotRef == "" {
		return nil, errors.New("snapshot not frozen")
	}
	raw, e := r.load(x.ctx, a, a.Run.SnapshotRef)
	if e != nil {
		return nil, e
	}
	s, e := snapshot.DecodeObject(raw)
	if e != nil {
		return nil, e
	}
	hash, e := snapshot.Hash(s)
	if e != nil {
		return nil, e
	}
	scope := sandbox.Scope{DeploymentID: r.cfg.Deployment, RunID: a.RunID, AttemptID: a.ID, ExecutionID: "t_" + a.ID}
	op, created, e := r.beginOperation(x, a, "financial_metrics", scope.ExecutionID, "tool", hash)
	if e != nil {
		return nil, e
	}
	if !created && op.Status == "completed" {
		return map[string]string{"metrics_ref": op.ResultRef}, nil
	}
	if !created {
		return nil, errors.New("tool outcome still unknown")
	}
	request, _ := json.Marshal(map[string]any{"schema_version": "0.1.0", "tool_name": "financial_metrics", "call_id": a.RunID + ".metrics", "input_hash": hash, "snapshot": s})
	result, toolErr := r.tools.RunScoped(x.ctx, "financial_metrics", request, 30*time.Second, scope)
	record, _ := json.Marshal(result)
	c, cancel := context.WithTimeout(context.Background(), 5*time.Second)
	defer cancel()
	ref, e := r.save(c, a, record, "tool_result")
	if e != nil {
		return nil, e
	}
	if toolErr != nil {
		_ = r.tasks.FailOperation(c, a.ID, a.Token, op.ID, ref.SHA256, result.ExitConfirmed && result.CleanupComplete)
		return nil, toolErr
	}
	if !result.ExitConfirmed || !result.CleanupComplete {
		return nil, errors.New("tool exit not proven")
	}
	e = r.completeExitedOperation(c, a, op.ID, ref.SHA256)
	return map[string]string{"metrics_ref": ref.SHA256}, e
}
func (r *Runtime) candidate(x *activeAttempt, a taskstore.Attempt, obj map[string]any) (any, error) {
	if len(obj) != 3 || obj["snapshot_id"] != a.RunID || obj["snapshot_hash"] != a.Run.SnapshotRef {
		return nil, errors.New("candidate identity mismatch")
	}
	sha, ok := obj["metrics_ref"].(string)
	if !ok {
		return nil, errors.New("candidate has no metrics")
	}
	raw, e := r.load(x.ctx, a, sha)
	if e != nil {
		return nil, e
	}
	var tool sandbox.Result
	if json.Unmarshal(raw, &tool) != nil || !tool.ExitConfirmed || !tool.CleanupComplete {
		return nil, errors.New("candidate references invalid tool")
	}
	candidate, _ := json.Marshal(map[string]any{"stage": "S3", "source_mode": a.Run.SourceMode, "run_id": a.RunID, "snapshot_hash": a.Run.SnapshotRef, "metrics_ref": sha, "status": "checkpoint_ready", "formal_report": false})
	ref, e := r.save(x.ctx, a, candidate, "analysis_checkpoint")
	if e != nil {
		return nil, e
	}
	e = r.tasks.RecordCandidate(x.ctx, a.ID, a.Token, ref.SHA256)
	return map[string]bool{"accepted": e == nil}, e
}

func (r *Runtime) reconcile(ctx context.Context) error {
	pending, e := r.tasks.PendingAttempts(ctx)
	if e != nil {
		return e
	}
	for _, a := range pending {
		ops, e := r.tasks.PendingOperations(ctx, a.ID)
		if e != nil {
			return e
		}
		for _, op := range ops {
			switch op.Kind {
			case "data":
				if a.Run.InputContract == taskstore.HistoryContract {
					if err := r.reconcileHistoryData(ctx, a, op); err != nil {
						return err
					}
					continue
				}
				client, e := dataapi.New(r.cfg.DataURL, r.cfg.DataToken)
				if e != nil {
					return e
				}
				if e = client.Connect(ctx); e != nil {
					return e
				}
				if client.InstanceID() != op.ServiceInstanceID {
					return errors.New("old data instance exit UNKNOWN; execution slot retained")
				}
				view, e := client.Cancel(ctx, op.PhysicalID)
				if e != nil {
					return e
				}
				if !dataapi.Terminal(view) {
					view, e = client.Wait(ctx, op.PhysicalID)
				}
				if e != nil || !dataapi.Terminal(view) {
					return errors.New("old data coroutine exit UNKNOWN")
				}
				ref, putErr := r.files.Put(view.Raw)
				if putErr != nil {
					return putErr
				}
				if e = r.rememberReceipt(ctx, a, op.ID, view, ref); e != nil {
					return e
				}
				if e = r.tasks.ReconcileOperation(ctx, a.ID, op.ID, ""); e != nil {
					return e
				}
				if e = r.deliverReceipt(ctx, client, op.ID, view); e != nil {
					return e
				}
			case "tool":
				toolName := op.LogicalKey
				if strings.HasPrefix(toolName, "tool_") {
					toolName = strings.TrimPrefix(toolName, "tool_")
				}
				proof, e := r.tools.ReconcileScoped(toolName, sandbox.Scope{DeploymentID: r.cfg.Deployment, RunID: a.RunID, AttemptID: a.ID, ExecutionID: op.PhysicalID})
				if e != nil || !proof.ExitConfirmed || !proof.CleanupComplete {
					return errors.New("old tool exit UNKNOWN; slot retained")
				}
				if e = r.tasks.ReconcileOperation(ctx, a.ID, op.ID, ""); e != nil {
					return e
				}
			case "model":
				// Its local SDK request is owned by this Worker. Settle only
				// after independent Worker exit proof below, never by timeout.
				continue
			default:
				return errors.New("unreconciled side effect; slot retained")
			}
		}
		proof, e := r.workersForRun(a.Run).StopAndRemove(ctx, intent(a))
		if e != nil || !proof.ExitConfirmed || !proof.CleanupComplete {
			return errors.New("old worker exit UNKNOWN; slot retained")
		}
		if a.WorkerID != "" && proof.ContainerID != "" && a.WorkerID != proof.ContainerID {
			return errors.New("worker identity changed")
		}
		if a.WorkerID == "" && proof.ContainerID != "" {
			if e = r.tasks.ReconcileWorker(ctx, a.ID, a.WorkerName, a.WorkerImage, proof.ContainerID); e != nil {
				return e
			}
			a.WorkerID = proof.ContainerID
		}
		for _, op := range ops {
			if op.Kind == "model" {
				if e = r.tasks.ReconcileOperation(ctx, a.ID, op.ID, ""); e != nil {
					return e
				}
			}
		}
		exitCode := 0
		if proof.ExitCode != nil {
			exitCode = *proof.ExitCode
		}
		exitedAt := time.Now().UTC()
		if actual, parseErr := time.Parse(time.RFC3339Nano, proof.FinishedAt); parseErr == nil && !actual.IsZero() {
			exitedAt = actual
		} else if a.StartedAt != nil && proof.ContainerID != "" {
			return errors.New("worker execution end time UNKNOWN; slot retained")
		}
		if e = r.tasks.RecoverAttempt(ctx, a.ID, taskstore.ExitProof{ContainerID: a.WorkerID, WorkerExited: true, WorkerRemoved: true, ExitedAt: exitedAt, ExitCode: exitCode, ErrorCode: "CONTROLLER_RESTART"}); e != nil {
			return fmt.Errorf("reconcile attempt: %w", e)
		}
	}
	return nil
}
