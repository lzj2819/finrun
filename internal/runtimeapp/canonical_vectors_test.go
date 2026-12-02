package runtimeapp

import (
	"bytes"
	"encoding/hex"
	"encoding/json"
	"os"
	"path/filepath"
	"testing"
)

// Tri-language canonicalization vectors (附I #8): Go's agentJSON must produce
// the exact bytes pinned in the shared fixture. Floats never reach this path
// in production — regexpInteger rejects them — and the vectors assert only
// the allowed shapes.
func TestCanonicalVectors(t *testing.T) {
	raw, err := os.ReadFile(filepath.Join("..", "..", "contracts", "fixtures", "canonical-vectors.json"))
	if err != nil {
		t.Fatal(err)
	}
	var fixture struct {
		Cases []struct {
			Name             string          `json:"name"`
			Value            json.RawMessage `json:"value"`
			CanonicalUTF8Hex string          `json:"canonical_utf8_hex"`
		} `json:"cases"`
	}
	if json.Unmarshal(raw, &fixture) != nil {
		t.Fatal(err)
	}
	if len(fixture.Cases) == 0 {
		t.Fatal("no vectors")
	}
	for _, testCase := range fixture.Cases {
		var value any
		decoder := json.NewDecoder(bytes.NewReader(testCase.Value))
		decoder.UseNumber()
		if decoder.Decode(&value) != nil {
			t.Fatal(testCase.Name, err)
		}
		var out bytes.Buffer
		if err := agentJSON(&out, value, 0); err != nil {
			t.Fatalf("%s: %v", testCase.Name, err)
		}
		if hex.EncodeToString(out.Bytes()) != testCase.CanonicalUTF8Hex {
			t.Fatalf("%s: agentJSON bytes diverge from the pinned vector", testCase.Name)
		}
	}
}
