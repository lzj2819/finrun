package runtimeapp

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"net"
	"os"
	"path/filepath"
	"regexp"
	"strings"
	"sync"
	"testing"

	"finrun/internal/sandbox"
	"finrun/internal/snapshot"
	"finrun/internal/taskstore"
	"github.com/jackc/pgx/v5"
	"github.com/moby/moby/client"
)

const pilotCandidateEffect = "investigation_validate_candidate"
const maxPilotCandidateFrame = 16 << 20

// This adapter wraps only isolated pilot fixed tools. Worker startup and
// model HTTP use the original clients and cannot be captured here.
type pilotCandidateCapture struct {
	*client.Client
	mu         sync.Mutex
	active     *pilotCandidateFrame
	containers map[string]*pilotCandidateFrame
}

type pilotCandidateFrame struct {
	deployment, runID, attemptID string
	mu                           sync.Mutex
	body                         []byte
	overflow                     bool
}

func (c *pilotCandidateCapture) watch(deployment, runID, attemptID string) *pilotCandidateFrame {
	c.mu.Lock()
	defer c.mu.Unlock()
	frame := &pilotCandidateFrame{deployment: deployment, runID: runID, attemptID: attemptID}
	c.active = frame
	c.containers = make(map[string]*pilotCandidateFrame)
	return frame
}

func (c *pilotCandidateCapture) ContainerCreate(ctx context.Context, opts client.ContainerCreateOptions) (client.ContainerCreateResult, error) {
	result, err := c.Client.ContainerCreate(ctx, opts)
	if err == nil && opts.Config != nil && result.ID != "" {
		c.mu.Lock()
		defer c.mu.Unlock()
		labels, frame := opts.Config.Labels, c.active
		if frame != nil && labels["io.finrun.tool"] == pilotCandidateEffect &&
			labels["io.finrun.deployment"] == frame.deployment && labels["io.finrun.run_id"] == frame.runID &&
			labels["io.finrun.attempt_id"] == frame.attemptID {
			c.containers[result.ID] = frame
		}
	}
	return result, err
}

func (c *pilotCandidateCapture) ContainerAttach(ctx context.Context, id string, opts client.ContainerAttachOptions) (client.ContainerAttachResult, error) {
	result, err := c.Client.ContainerAttach(ctx, id, opts)
	if err == nil {
		c.mu.Lock()
		defer c.mu.Unlock()
		if frame := c.containers[id]; frame != nil {
			result.Conn = &pilotCandidateConn{Conn: result.Conn, frame: frame}
			delete(c.containers, id)
		}
	}
	return result, err
}

type pilotCandidateConn struct {
	net.Conn
	frame *pilotCandidateFrame
}

func (c *pilotCandidateConn) Write(data []byte) (int, error) {
	n, err := c.Conn.Write(data)
	c.frame.mu.Lock()
	defer c.frame.mu.Unlock()
	if len(c.frame.body)+n > maxPilotCandidateFrame {
		c.frame.overflow = true
		c.frame.body = nil
	}
	if !c.frame.overflow {
		c.frame.body = append(c.frame.body, data[:n]...)
	}
	return n, err
}

func (f *pilotCandidateFrame) bytes() []byte {
	f.mu.Lock()
	defer f.mu.Unlock()
	return bytes.Clone(f.body)
}

type pilotCandidateReplay struct {
	SchemaVersion    string `json:"schema_version"`
	Status           string `json:"status"`
	RunID            string `json:"run_id"`
	AttemptID        string `json:"attempt_id"`
	TraceFile        string `json:"trace_file"`
	EffectStatus     string `json:"effect_status,omitempty"`
	EffectInputFile  string `json:"effect_input_file,omitempty"`
	EffectInputHash  string `json:"effect_input_hash,omitempty"`
	EffectResultRef  string `json:"effect_result_ref,omitempty"`
	ReportContentSHA string `json:"expected_content_hash,omitempty"`
	MarkdownSHA      string `json:"expected_markdown_sha256,omitempty"`
	EffectErrorCode  string `json:"expected_effect_error,omitempty"`
}

func savePilotCandidateReplay(t *testing.T, ctx context.Context, r *Runtime, run taskstore.Run, attemptID, output, mode string,
	frame []byte, filingDigest, officialURL, configuredKey string) pilotCandidateReplay {
	t.Helper()
	record := pilotCandidateReplay{SchemaVersion: "cashflow-pilot-candidate-replay.1", Status: "not_reached",
		RunID: run.ID, AttemptID: attemptID, TraceFile: "cashflow-" + mode + "-trace.json"}
	err := r.pool.QueryRow(ctx, `SELECT o.status,o.input_hash,COALESCE(o.result_ref,'') FROM app.operations o
JOIN app.runs r ON r.id=o.run_id WHERE r.deployment=$1 AND r.owner_id=$2 AND r.id=$3
 AND o.attempt_id=$4 AND o.kind='tool' AND o.logical_key=$5`, r.cfg.Deployment, run.OwnerID, run.ID, attemptID, pilotCandidateEffect).
		Scan(&record.EffectStatus, &record.EffectInputHash, &record.EffectResultRef)
	switch {
	case errors.Is(err, pgx.ErrNoRows):
		// Redacted stage trace is the evidence when the publisher never ran.
	case err != nil:
		record.Status = "ledger_unavailable"
	case !bytes.HasSuffix(frame, []byte("\n")):
		record.Status = "candidate_frame_unavailable"
	default:
		raw := bytes.TrimSuffix(frame, []byte("\n"))
		if snapshot.Digest(raw) != record.EffectInputHash ||
			!publicPilotCandidateFrame(raw, run, filingDigest, officialURL, configuredKey) {
			record.Status = "candidate_frame_refused"
			break
		}
		record.EffectInputFile = "cashflow-" + mode + "-candidate-input.json"
		if err := os.WriteFile(filepath.Join(output, record.EffectInputFile), raw, 0600); err != nil {
			t.Fatal("could not retain the checked public candidate frame")
		}
		record.Status = "captured"
		capturePilotEffectOutcome(ctx, r, run, &record)
	}
	pilotJSON(t, filepath.Join(output, "cashflow-"+mode+"-candidate-replay.json"), record)
	return record
}

func capturePilotEffectOutcome(ctx context.Context, r *Runtime, run taskstore.Run, record *pilotCandidateReplay) {
	a := taskstore.Attempt{Run: run, RunID: run.ID}
	switch record.EffectStatus {
	case "completed":
		value, err := r.toolData(ctx, a, record.EffectResultRef)
		report, _ := value["report"].(map[string]any)
		if markdown, ok := value["markdown"].(string); err == nil && ok && investigationAnchorHash.MatchString(str(report, "content_hash")) {
			record.ReportContentSHA = str(report, "content_hash")
			record.MarkdownSHA = snapshot.Digest([]byte(markdown))
		}
	case "failed":
		raw, err := r.load(ctx, a, record.EffectResultRef)
		var execution sandbox.Result
		if err == nil && json.Unmarshal(raw, &execution) == nil && execution.ExitConfirmed && execution.CleanupComplete {
			frame, _ := snapshot.DecodeObject(execution.Stdout)
			failure, _ := frame["error"].(map[string]any)
			if code := str(failure, "code"); stableFailure.MatchString(code) {
				record.EffectErrorCode = code
			}
		}
	}
}

var pilotPrivateValue = regexp.MustCompile(`(?i)(postgres(?:ql)?://|file://|https?://(?:localhost|127[.]0[.]0[.]1|host[.]docker[.]internal)(?:[:/]|$)|bearer[[:space:]]+[a-z0-9._-]{16,}|\bsk-[a-z0-9_-]{16,}|[?&](?:api[_-]?key|access[_-]?token|password|signature)=)`)

func publicPilotCandidateFrame(raw []byte, run taskstore.Run, filingDigest, officialURL, configuredKey string) bool {
	value, err := snapshot.DecodeObject(raw)
	if err != nil || run.SourceMode != "online" || !investigationRun(run) ||
		!only(value, "schema_version", "tool_name", "call_id", "input_hash", "analysis_input", "report_input") ||
		str(value, "schema_version") != "investigation-effect.1" || str(value, "tool_name") != pilotCandidateEffect ||
		str(value, "call_id") != run.ID+"."+pilotCandidateEffect || str(value, "input_hash") != run.SnapshotRef ||
		!investigationAnchorHash.MatchString(filingDigest) || !strings.HasPrefix(officialURL, "https://") {
		return false
	}
	input, _ := value["analysis_input"].(map[string]any)
	actual, hashErr := agentHash(input)
	anchor, _ := input["report_anchor"].(map[string]any)
	provenance, _ := input["provenance"].(map[string]any)
	documents, _ := input["documents"].([]any)
	manifests, _ := input["manifests"].([]any)
	if hashErr != nil || actual != run.SnapshotRef || str(anchor, "question_id") != "cashflow_r03" ||
		str(provenance, "source_mode") != "online" || len(documents) != 1 || len(manifests) != 1 {
		return false
	}
	document, _ := documents[0].(map[string]any)
	manifest, _ := manifests[0].(map[string]any)
	source, _ := manifest["source"].(map[string]any)
	report, _ := value["report_input"].(map[string]any)
	metadata, _ := report["metadata"].(map[string]any)
	if str(document, "document_sha256") != filingDigest || str(manifest, "document_sha256") != filingDigest ||
		str(source, "official_url") != officialURL || str(metadata, "run_id") != run.ID ||
		str(metadata, "input_hash") != run.SnapshotRef ||
		!only(report, "plan", "claims", "decisions", "retrieval", "metadata", "revision_budget_exhausted") {
		return false
	}
	return !pilotHasPrivateCandidateContent(value, configuredKey)
}

func pilotHasPrivateCandidateContent(value any, configuredKey string) bool {
	switch item := value.(type) {
	case map[string]any:
		for key, child := range item {
			key = strings.ReplaceAll(strings.ReplaceAll(strings.ToLower(key), "_", ""), "-", "")
			switch key {
			case "authorization", "auth", "apikey", "modelkey", "password", "secret", "clientsecret", "token", "accesstoken", "refreshtoken",
				"cookie", "cookies", "headers", "requestheaders", "credentials", "checkpointdsn",
				"rawrequest", "rawresponse", "providerrequest", "providerresponse", "messages", "filepath", "hostpath":
				return true
			}
			if pilotHasPrivateCandidateContent(child, configuredKey) {
				return true
			}
		}
	case []any:
		for _, child := range item {
			if pilotHasPrivateCandidateContent(child, configuredKey) {
				return true
			}
		}
	case string:
		return configuredKey != "" && strings.Contains(item, configuredKey) || pilotPrivateValue.MatchString(item)
	}
	return false
}

func TestPilotCandidateReplayRequiresPublicBoundInput(t *testing.T) {
	digest := strings.Repeat("b", 64)
	const officialURL = "https://example.invalid/filing.pdf"
	const configuredKey = "configured-key-test-value"
	for _, name := range []string{"public", "private key", "provider message", "bearer", "private endpoint", "different filing", "sample", "wrong snapshot"} {
		t.Run(name, func(t *testing.T) {
			run := canaryRunFixture()
			run.SourceMode = "online"
			source := map[string]any{"official_url": officialURL}
			provenance := map[string]any{"source_mode": "online"}
			claim := map[string]any{"statement": "公司公开披露的测试结论。"}
			if name == "private key" {
				claim["statement"] = configuredKey
			} else if name == "provider message" {
				claim["messages"] = []any{"opaque reply"}
			} else if name == "bearer" {
				claim["statement"] = "Bearer some-synthetic-token"
			} else if name == "private endpoint" {
				claim["statement"] = "http://host.docker.internal:8000/"
			} else if name == "different filing" {
				source["official_url"] = "https://example.invalid/other.pdf"
			} else if name == "sample" {
				provenance["source_mode"] = "sample"
			}
			input := map[string]any{"report_anchor": map[string]any{"question_id": "cashflow_r03"},
				"documents":  []any{map[string]any{"document_sha256": digest}},
				"manifests":  []any{map[string]any{"document_sha256": digest, "source": source}},
				"provenance": provenance}
			hash, err := agentHash(input)
			if err != nil {
				t.Fatal(err)
			}
			run.SnapshotRef = hash
			if name == "wrong snapshot" {
				run.SnapshotRef = strings.Repeat("c", 64)
			}
			report := map[string]any{"plan": map[string]any{}, "claims": []any{claim},
				"decisions": []any{}, "retrieval": map[string]any{}, "revision_budget_exhausted": false,
				"metadata": map[string]any{"run_id": run.ID, "input_hash": run.SnapshotRef}}
			raw, err := json.Marshal(map[string]any{"schema_version": "investigation-effect.1", "tool_name": pilotCandidateEffect,
				"call_id": run.ID + "." + pilotCandidateEffect, "input_hash": run.SnapshotRef, "analysis_input": input, "report_input": report})
			if err != nil {
				t.Fatal(err)
			}
			if accepted := publicPilotCandidateFrame(raw, run, digest, officialURL, configuredKey); accepted != (name == "public") {
				t.Fatal("unexpected public replay screening result", accepted)
			}
		})
	}
}

type pilotPartialWriteConn struct{ net.Conn }

func (pilotPartialWriteConn) Write(data []byte) (int, error) {
	return len(data) / 2, nil
}

func TestPilotCandidateTapPreservesOnlyDeliveredBytes(t *testing.T) {
	frame := &pilotCandidateFrame{}
	wire := &pilotCandidateConn{Conn: pilotPartialWriteConn{}, frame: frame}
	n, err := wire.Write([]byte("one!extra"))
	if err != nil || n != 4 || string(frame.bytes()) != "one!" {
		t.Fatal("pilot tap changed delivery or fabricated captured input")
	}
}
