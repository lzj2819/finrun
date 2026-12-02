package taskstore

import (
	"flag"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

var updateDiagram = flag.Bool("update-state-diagram", false, "rewrite docs/design/run-state-machine.md from the transition table")

// The full from × to matrix. Allowed pairs are exactly the table edges; the
// checkpoint_ready destination additionally requires the legacy contract.
func TestRunTransitionMatrix(t *testing.T) {
	allowed := map[string]bool{}
	byEvent := map[string]string{}
	for _, tr := range runTransitions {
		allowed[tr.from+"->"+tr.to] = true
		// Next() picks the first match; every event except finish has a
		// deterministic destination per status because finish targets are
		// caller-chosen (failed/cancelled/...).
		key := tr.from + "|" + string(tr.event)
		if previous, exists := byEvent[key]; exists && tr.event != TransitionFinish && previous != tr.to {
			t.Fatalf("ambiguous event %s from %s: %s vs %s", tr.event, tr.from, previous, tr.to)
		}
		byEvent[key] = tr.to
		if !validRunStatus(tr.from) || !validRunStatus(tr.to) {
			t.Fatalf("transition references unknown status %s->%s", tr.from, tr.to)
		}
	}
	terminals := map[string]bool{}
	for _, from := range RunStatuses {
		hasOutgoing := false
		for _, to := range RunStatuses {
			if transitionAllowed(from, to) {
				hasOutgoing = true
				if err := requireTransition(from, to, "legacy"); err != nil {
					t.Fatalf("table edge rejected: %s->%s (%v)", from, to, err)
				}
			}
		}
		terminals[from] = !hasOutgoing
	}
	for _, terminal := range []string{"succeeded", "failed", "cancelled", "checkpoint_ready"} {
		if !terminals[terminal] {
			t.Fatalf("%s must be terminal", terminal)
		}
	}
	for _, resumable := range []string{"paused", "interrupted"} {
		if terminals[resumable] {
			t.Fatalf("%s must be resumable, not terminal", resumable)
		}
	}
}

func TestCheckpointReadyDestinationIsLegacyOnly(t *testing.T) {
	if err := requireTransition("running", "checkpoint_ready", "legacy"); err != nil {
		t.Fatal("legacy checkpoint finish rejected", err)
	}
	if err := requireTransition("running", "checkpoint_ready", HistoryContract); err == nil {
		t.Fatal("non-legacy run may settle at checkpoint_ready")
	}
	for _, contract := range []string{"", "history.1", "future.9"} {
		if err := requireTransition("running", "checkpoint_ready", contract); err == nil {
			t.Fatalf("contract %q may settle at checkpoint_ready", contract)
		}
	}
}

func TestNextEventDestinations(t *testing.T) {
	cases := []struct {
		from string
		ev   TransitionEvent
		to   string
	}{
		{"queued", TransitionClaim, "starting"},
		{"starting", TransitionStart, "running"},
		{"running", TransitionRecover, "interrupted"},
		{"starting", TransitionRecover, "interrupted"},
		{"paused", TransitionResume, "queued"},
		{"interrupted", TransitionResume, "queued"},
	}
	for _, c := range cases {
		to, ok := Next(c.from, c.ev)
		if !ok || to != c.to {
			t.Fatalf("Next(%s,%s) = %s/%v want %s", c.from, c.ev, to, ok, c.to)
		}
	}
	if _, ok := Next("succeeded", TransitionClaim); ok {
		t.Fatal("terminal status must not claim")
	}
	if _, ok := Next("failed", TransitionResume); ok {
		t.Fatal("failed runs are never resumed")
	}
}

// The committed diagram must match the table exactly, so code and
// documentation cannot drift. Regenerate with:
//
//	go test ./internal/taskstore -run TestRunStateMachineDiagram -update-state-diagram
func TestRunStateMachineDiagram(t *testing.T) {
	path := filepath.Join("..", "..", "docs", "design", "run-state-machine.md")
	var b strings.Builder
	b.WriteString("# 运行状态机（自动生成，勿手改）\n\n")
	b.WriteString("来源：`internal/taskstore/state_machine.go` 的转换表。重新生成：\n")
	b.WriteString("`go test ./internal/taskstore -run TestRunStateMachineDiagram -update-state-diagram`。\n\n")
	b.WriteString("```mermaid\nstateDiagram-v2\n    [*] --> queued\n")
	outgoing := map[string]bool{}
	for _, tr := range runTransitions {
		outgoing[tr.from] = true
		label := string(tr.event)
		if tr.legacy {
			label += " (仅旧链)"
		}
		b.WriteString("    " + tr.from + " --> " + tr.to + ": " + label + "\n")
	}
	for _, status := range RunStatuses {
		if !outgoing[status] {
			b.WriteString("    " + status + " --> [*]\n")
		}
	}
	b.WriteString("```\n")
	generated := b.String()
	if *updateDiagram {
		if err := os.WriteFile(path, []byte(generated), 0644); err != nil {
			t.Fatal(err)
		}
		return
	}
	current, err := os.ReadFile(path)
	if err != nil {
		t.Fatal("diagram missing; regenerate with -update-state-diagram:", err)
	}
	if string(current) != generated {
		t.Fatal("docs/design/run-state-machine.md diverges from the transition table; regenerate with -update-state-diagram")
	}
}
