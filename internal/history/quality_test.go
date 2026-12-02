package history

import (
	"encoding/json"
	"testing"
)

func TestBalanceChecksMatchPythonGolden(t *testing.T) {
	var cases []struct {
		Envelope json.RawMessage `json:"envelope"`
		Checks   json.RawMessage `json:"checks"`
	}
	if err := json.Unmarshal(fixture(t, "history-quality-controlled.json"), &cases); err != nil {
		t.Fatal(err)
	}
	for _, c := range cases {
		env, err := Validate(c.Envelope)
		if err != nil {
			t.Fatal(err)
		}
		got, err := MarshalQualityChecks(env)
		if err != nil {
			t.Fatal(err)
		}
		var want any
		if err := json.Unmarshal(c.Checks, &want); err != nil {
			t.Fatal(err)
		}
		canonical, err := Canonical(want)
		if err != nil {
			t.Fatal(err)
		}
		if string(got) != string(canonical) {
			t.Fatalf("Go/Python mismatch\ngot  %s\nwant %s", got, canonical)
		}
	}
}
