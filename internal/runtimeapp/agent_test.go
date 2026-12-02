package runtimeapp

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"strconv"
	"strings"
	"testing"
)

func sha256Text(s string) string { v := sha256.Sum256([]byte(s)); return hex.EncodeToString(v[:]) }

func agentRequest(r *Runtime, attemptID, token string, epoch int64, action string, payload map[string]any) *httptest.ResponseRecorder {
	raw, _ := json.Marshal(payload)
	q := httptest.NewRequest(http.MethodPost, "/internal/v2/attempts/"+attemptID+"/actions/"+action, strings.NewReader(string(raw)))
	q.SetPathValue("attempt", attemptID)
	q.SetPathValue("action", action)
	q.Header.Set("Authorization", "Bearer "+token)
	q.Header.Set("X-FinRun-Epoch", strconv.FormatInt(epoch, 10))
	w := httptest.NewRecorder()
	r.agentAction(w, q)
	return w
}
func TestPGAgentModelPermitAndReceiptReuse(t *testing.T) {
	ctx, r, a := regressionRuntime(t)
	r.cfg.ModelKey = "test-only-placeholder-key"
	parse := func(w *httptest.ResponseRecorder) map[string]any {
		t.Helper()
		if w.Code != 200 {
			t.Fatalf("agent API HTTP %d", w.Code)
		}
		var m map[string]any
		if json.Unmarshal(w.Body.Bytes(), &m) != nil {
			t.Fatal("invalid reply")
		}
		return m
	}
	hashed := strings.Repeat("a", 64)
	permit := parse(agentRequest(r, a.ID, a.Token, a.Epoch, "permit", map[string]any{"step_id": "decide_1", "input_hash": hashed}))
	payload := map[string]any{"step_id": "decide_1", "step_token": permit["step_token"], "logical_key": "decide_1", "input_hash": hashed}
	denied := agentRequest(r, a.ID, "wrong-token", a.Epoch, "model_begin", payload)
	if denied.Code != 401 {
		t.Fatal("wrong attempt authorized")
	}
	begun := parse(agentRequest(r, a.ID, a.Token, a.Epoch, "model_begin", payload))
	if begun["dispatch"] != true {
		t.Fatal("new send was not reserved")
	}
	response := map[string]any{"model": "actual-provider-model", "finish_reason": "stop", "usage": nil, "message": map[string]any{"role": "assistant", "content": "{\"decision\":\"stop\"}"}}
	saved := parse(agentRequest(r, a.ID, a.Token, a.Epoch, "model_finish", map[string]any{"step_id": "decide_1", "step_token": permit["step_token"], "operation_id": begun["operation_id"], "response": response}))
	replay := parse(agentRequest(r, a.ID, a.Token, a.Epoch, "model_begin", payload))
	if replay["dispatch"] != false || replay["model_ref"] != saved["model_ref"] {
		t.Fatal("lost response caused another model dispatch")
	}
	current, err := r.tasks.Get(ctx, a.Run.OwnerID, a.RunID)
	if err != nil || current.ModelBudgetUsed != 1 {
		t.Fatal("model send budget was reset or doubled")
	}
	pending, err := r.tasks.PendingOperations(ctx, a.ID)
	if err != nil || len(pending) != 0 {
		t.Fatal("closed model request left a pending execution")
	}
}
func TestAgentHashPreservesArraysIntegersAndUnicode(t *testing.T) {
	raw := []byte("{\"z\":null,\"array\":[\"中<&\",2,true],\"a\":\"line\u2028sep\"}")
	// Exact Python canonical encoding, including literal U+2028 and non-HTML escaping.
	expected := "{\"a\":\"line\u2028sep\",\"array\":[\"中<&\",2,true],\"z\":null}"
	var decoded map[string]any
	d := json.NewDecoder(strings.NewReader(string(raw)))
	d.UseNumber()
	if d.Decode(&decoded) != nil {
		t.Fatal("bad vector")
	}
	hash, err := agentHash(decoded)
	if err != nil {
		t.Fatal(err)
	}
	want, err := agentHash(map[string]any{"a": "line\u2028sep", "array": []any{"中<&", json.Number("2"), true}, "z": nil})
	if err != nil || hash != want {
		t.Fatal("canonical input varies with object order")
	}
	// Compare bytes independently of the recursive hashing path.
	if hash != sha256Text(expected) {
		t.Fatal("request hash differs from Python canonical vector")
	}
	if _, err = agentHash(map[string]any{"bad": json.Number("2.0")}); err == nil {
		t.Fatal("float request identity accepted")
	}
}
