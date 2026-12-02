package artifacts

import (
	"encoding/base64"
	"encoding/json"
	"os"
	"testing"

	"finrun/internal/snapshot"
)

func sourceEnvelope(t *testing.T) map[string]any {
	t.Helper()
	raw, err := os.ReadFile("../../contracts/fixtures/tool_metrics_sample.json")
	if err != nil {
		t.Fatal(err)
	}
	request, err := snapshot.DecodeObject(raw)
	if err != nil {
		t.Fatal(err)
	}
	s := request["snapshot"].(map[string]any)
	s["source_mode"] = "online"
	s["snapshot_id"] = "online.test"
	s["company"].(map[string]any)["code"] = "600519"
	body := []byte(`{"source":"controlled test; not live"}`)
	hash := snapshot.Digest(body)
	evidence := []map[string]any{}
	for _, side := range []string{"current", "previous"} {
		b := s[side].(map[string]any)
		for field, v := range b["fields"].(map[string]any) {
			f := v.(map[string]any)
			evidence = append(evidence, map[string]any{"id": f["source_ref"], "raw_response_sha256": hash, "raw_field": field, "report_date": b["period"].(map[string]any)["end"], "value_decimal": f["value_decimal"]})
		}
	}
	input, _ := snapshot.Hash(s)
	projection, _ := snapshot.EffectiveProjection(s)
	effective, _ := snapshot.Hash(projection)
	return map[string]any{"schema_version": "0.2.0", "snapshot": s, "input_hash": input, "effective_hash": effective, "company_metadata": map[string]any{"code":"600519","exchange":"SH","name":s["company"].(map[string]any)["name"],"security_category":"A股","company_type":"4"}, "announcement": map[string]any{"announcement_id": "test","period":s["current"].(map[string]any)["period"],"is_revision":false,"is_full_report":true,"latest_status":"source_confirmed_latest"}, "source_version": map[string]any{"mapping_version": "test","announcement_id":"test","period_end":"2026-06-30"}, "evidence": evidence, "raw_responses": []map[string]any{{"id": "raw.1", "body_base64": base64.StdEncoding.EncodeToString(body), "sha256": hash, "bytes": len(body)}}}
}
func TestFreezeVerifiesThenCommitsOwnership(t *testing.T) {
	s, err := New(t.TempDir())
	if err != nil {
		t.Fatal(err)
	}
	env := sourceEnvelope(t)
	raw, _ := json.Marshal(env)
	frozen, err := s.FreezeOnline("owner", "run.1", raw)
	if err != nil {
		t.Fatal(err)
	}
	if frozen.InputHash != env["input_hash"] || frozen.Receipt.SHA256 == "" {
		t.Fatal("incomplete frozen receipt")
	}
	if _, err = s.Get(frozen.Snapshot); err != nil {
		t.Fatal(err)
	}
	if _, err = s.FreezeOnline("owner", "run.1", raw); err != nil {
		t.Fatal("identical save is not idempotent", err)
	}
}
func TestFreezeRejectsCorruptOrUnboundSources(t *testing.T) {
	for _, kind := range []string{"hash", "effective", "raw", "evidence", "mode", "period"} {
		t.Run(kind, func(t *testing.T) {
			env := sourceEnvelope(t)
			switch kind {
			case "hash":
				env["input_hash"] = snapshot.Digest([]byte("bad"))
			case "effective":
				env["effective_hash"] = snapshot.Digest([]byte("bad"))
			case "raw":
				env["raw_responses"].([]map[string]any)[0]["bytes"] = 0
			case "evidence":
				env["evidence"].([]map[string]any)[0]["value_decimal"] = "wrong"
			case "mode":
				env["snapshot"].(map[string]any)["source_mode"] = "sample"
			case "period":
				env["snapshot"].(map[string]any)["previous"].(map[string]any)["period"].(map[string]any)["end"] = "2025-12-31"
			}
			raw, _ := json.Marshal(env)
			s, err := New(t.TempDir())
			if err != nil {
				t.Fatal(err)
			}
			if _, err = s.FreezeOnline("owner", "run", raw); err == nil {
				t.Fatal("accepted corrupted envelope")
			}
		})
	}
}
