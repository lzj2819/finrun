package snapshot

import (
	"encoding/hex"
	"encoding/json"
	"os"
	"testing"
)

func TestSharedPythonHashVectors(t *testing.T) {
	raw, err := os.ReadFile("../../contracts/fixtures/snapshot_hash_vectors.json")
	if err != nil {
		t.Fatal(err)
	}
	var file struct {
		Vectors []struct {
			Name     string          `json:"name"`
			Snapshot json.RawMessage `json:"snapshot"`
			Hex      string          `json:"canonical_utf8_hex"`
			SHA      string          `json:"sha256"`
		} `json:"vectors"`
	}
	if err = json.Unmarshal(raw, &file); err != nil {
		t.Fatal(err)
	}
	if len(file.Vectors) < 2 {
		t.Fatal("missing nontrivial shared vectors")
	}
	for _, v := range file.Vectors {
		t.Run(v.Name, func(t *testing.T) {
			s, err := DecodeObject(v.Snapshot)
			if err != nil {
				t.Fatal(err)
			}
			result, err := Canonical(s)
			if err != nil {
				t.Fatal(err)
			}
			if hex.EncodeToString(result) != v.Hex {
				t.Fatal("Go canonical bytes differ from Python vector")
			}
			if Digest(result) != v.SHA {
				t.Fatalf("hash mismatch got %s expected %s", Digest(result), v.SHA)
			}
		})
	}
}

func TestRejectAmbiguousOrLossyJSON(t *testing.T) {
	for _, raw := range []string{`{"x":null,"x":"duplicate"}`, `{"x":"\ud800"}`, `{"x":"\udc00"}`, `{"x":"\ud800\u2028"}`, `{"a":{}} {}`, `{"x":"\ud800\\udfff"}`} {
		if _, err := DecodeObject([]byte(raw)); err == nil {
			t.Fatalf("accepted %s", raw)
		}
	}
	for _, raw := range []string{`{"x":"\ud83d\ude00"}`, `{"x":"\\ud800"}`} {
		if _, err := DecodeObject([]byte(raw)); err != nil {
			t.Fatal(err)
		}
	}
}

func TestCanonicalRejectsNumbersAndNonASCIIKeys(t *testing.T) {
	for _, raw := range []string{`{"x":1}`, `{"x":true}`, `{"x":[]}`, `{"中文":null}`} {
		s, err := DecodeObject([]byte(raw))
		if err != nil {
			t.Fatal(err)
		}
		if _, err = Canonical(s); err == nil {
			t.Fatalf("accepted %s", raw)
		}
	}
}

func TestEffectiveHashIgnoresOnlyProvenance(t *testing.T) {
	raw, err := os.ReadFile("../../contracts/fixtures/tool_metrics_sample.json")
	if err != nil {
		t.Fatal(err)
	}
	obj, err := DecodeObject(raw)
	if err != nil {
		t.Fatal(err)
	}
	s := obj["snapshot"].(map[string]any)
	if err = Validate(s, false); err != nil {
		t.Fatal(err)
	}
	p, _ := EffectiveProjection(s)
	hash, _ := Hash(p)
	s["snapshot_id"] = "sample.other"
	f := s["current"].(map[string]any)["fields"].(map[string]any)["revenue"].(map[string]any)
	f["source_ref"] = "different.raw"
	p, _ = EffectiveProjection(s)
	again, _ := Hash(p)
	if hash != again {
		t.Fatal("volatile reference changed effective hash")
	}
	f["value_decimal"] = "901"
	p, _ = EffectiveProjection(s)
	changed, _ := Hash(p)
	if hash == changed {
		t.Fatal("changed values did not change effective hash")
	}
}
