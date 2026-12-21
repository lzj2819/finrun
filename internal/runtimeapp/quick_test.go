package runtimeapp

import (
	"bytes"
	"encoding/json"
	"finrun/internal/history"
	"finrun/internal/snapshot"
	"finrun/internal/taskstore"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"testing"
)

func TestQuickIsolation(t *testing.T) {
	run := taskstore.Run{InputContract: taskstore.HistoryContract, PipelineKind: "history_view", HistoryRequest: json.RawMessage(`{"quick":true}`)}
	if !run.Quick() || intent(taskstore.Attempt{Run: run}).PipelineKind != "history_check" || taskstore.BudgetFor(run.PipelineKind).ModelSends != 0 {
		t.Fatal("wrong driver")
	}
	run.PipelineKind = "history_research"
	if run.Quick() {
		t.Fatal("research downgraded")
	}
}

func TestQuickReplay(t *testing.T) {
	names := []string{"cn", "hk-total-v2", "us", "cn-unknown-v2"}
	if os.Getenv("FINRUN_QUICK_SAMPLE") != "" {
		names = append(names, "cscec")
	}
	if os.Getenv("FINRUN_QUICK_MOUTAI") != "" {
		names = append(names, "moutai")
	}
	for _, name := range names {
		t.Run(name, func(t *testing.T) {
			path := "../../contracts/fixtures/history-analysis-" + name + "-controlled.json"
			label := "受控测试样本"
			if name == "cscec" {
				path = os.Getenv("FINRUN_QUICK_SAMPLE")
				label = "本地历史快照回放"
			}
			if name == "moutai" {
				path = os.Getenv("FINRUN_QUICK_MOUTAI")
				label = "本地历史快照回放"
			}
			raw, err := os.ReadFile(path)
			if err != nil {
				t.Fatal(err)
			}
			env, err := history.ValidateAnalysis(raw)
			if err != nil {
				t.Fatal(err)
			}
			p, err := history.BuildAnalysis(env)
			if err != nil {
				t.Fatal(err)
			}
			input, _ := json.Marshal(p)
			if _, err := exec.LookPath("python"); err != nil {
				t.Skip("python unavailable")
			}
			cmd := exec.Command("python", "-B", "-c", `
import json,sys
sys.path.insert(0,'../../python')
from finrun_worker.history import run, Bootstrap
from finrun_tools.history import observation
steps=[]
def send(boot, step, payload):
    steps.append(step)
    if step=='fetch':
        return dict(snapshot_id=boot.run_id, snapshot_hash='a'*64)
    assert step=='metrics' and payload=={}
    print(json.dumps(observation(json.load(sys.stdin.buffer))))
    return dict(metrics_ref='b'*64)
result=run(Bootstrap('quick','attempt',1,'unused','unused',5),send)
assert steps==['fetch','metrics'] and result['status']=='history_check_ready'
`)
			cmd.Stdin = bytes.NewReader(input)
			out, err := cmd.CombinedOutput()
			if err != nil {
				t.Fatal(err, string(out))
			}
			data, err := snapshot.DecodeObject(out)
			if err != nil {
				t.Fatal(err)
			}
			b, err := quickBrief(p, data, label)
			if strings.HasPrefix(name, "cn") {
				if err == nil {
					t.Fatal("ineligible")
				}
				t.Log(p.Eligibility.State)
				return
			}
			if err != nil {
				t.Fatal(err)
			}
			if dir := os.Getenv("FINRUN_DISCLOSURES"); dir != "" && name == "cscec" {
				run := taskstore.Run{CompanyCode: "601668", SourceMode: "online", Market: "CN", AnalysisRef: snapshot.Digest(raw)}
				attachNotes(dir, run, b)
				if b.Disclosures == nil || len(b.Disclosures.Items) != 3 {
					t.Fatal("missing disclosure")
				}
			}
			rawBrief, _ := json.Marshal(b)
			for _, want := range map[string][]string{"cscec": {"377.89", "453.93", "-831.82", "447.35", "2026-09-30"}, "us": {"暂无可核实的核心指标"}, "hk-total-v2": {"13.86%"}}[name] {
				if !bytes.Contains(rawBrief, []byte(want)) {
					t.Fatalf("missing %s", want)
				}
			}
			t.Log(b.Title, len(b.Rows), len(b.Findings))
			if dir := os.Getenv("FINRUN_QUICK_OUTPUT"); dir != "" {
				if err = os.MkdirAll(dir, 0755); err != nil {
					t.Fatal(err)
				}
				raw, _ := json.Marshal(b)
				if err = os.WriteFile(filepath.Join(dir, name+".json"), raw, 0644); err != nil {
					t.Fatal(err)
				}
				for f, ext := range map[string]string{"html": "html", "brief": "md", "brief_bundle": "zip"} {
					a, e := b.export(f)
					if e != nil {
						t.Fatal(e)
					}
					if e = os.WriteFile(filepath.Join(dir, name+"."+ext), a.Data, 0644); e != nil {
						t.Fatal(e)
					}
				}
			}
			if name == "cscec" {
				for _, period := range p.Periods {
					if period.End != p.DisplayPeriods[0] {
						continue
					}
					cash := period.Fields["operating_cash_flow"]
					usd := "USD"
					cash.Currency = &usd
					period.Fields["operating_cash_flow"] = cash
				}
				other, e := quickBrief(p, data, label)
				if e != nil {
					t.Fatal(e)
				}
				for _, src := range other.Sources {
					if src.Anchor == "cashflow_profit_gap" {
						t.Fatal("mixed currencies")
					}
				}
			}
			data["history_input_hash"] = "wrong"
			if _, err := quickBrief(p, data, ""); err == nil {
				t.Fatal("wrong snapshot")
			}
		})
	}
}
