package runtimeapp

import (
	"archive/zip"
	"bytes"
	"os"
	"path/filepath"
	"testing"

	"finrun/internal/snapshot"
)

func TestResearchReader4ControlledCrossLanguageBundle(t *testing.T) {
	base := filepath.Join("..", "..", "contracts", "fixtures")
	raw, err := os.ReadFile(filepath.Join(base, "research-reader4-controlled.json"))
	if err != nil {
		t.Fatal(err)
	}
	markdown, err := os.ReadFile(filepath.Join(base, "research-reader4-controlled.md"))
	if err != nil {
		t.Fatal(err)
	}
	body, err := snapshot.DecodeObject(raw)
	if err != nil {
		t.Fatal(err)
	}
	reading := body["reading"].(map[string]any)
	if str(reading, "schema_version") != "research-reading.4.0" || str(reading, "policy_version") != "reading-policy.4.0" {
		t.Fatal("unexpected reading4 fixture")
	}
	if _, ok := reading["evidence_manifest"].(map[string]any); !ok {
		t.Fatal("evidence manifest is missing")
	}
	expected, err := researchReader3Markdown(reading)
	if err != nil || !bytes.Equal([]byte(expected), markdown) {
		i := 0
		for i < len(expected) && i < len(markdown) && expected[i] == markdown[i] {
			i++
		}
		t.Fatalf("Go and Python reader4 Markdown differ at %d; go=%q python=%q; %v", i,
			expected[max(0, i-40):min(len(expected), i+80)], markdown[max(0, i-40):min(len(markdown), i+80)], err)
	}
	zipped, err := research28Bundle(body, raw, markdown)
	if err != nil {
		t.Fatal(err)
	}
	archive, err := zip.NewReader(bytes.NewReader(zipped), int64(len(zipped)))
	if err != nil {
		t.Fatal(err)
	}
	for _, file := range archive.File {
		if file.Name == "report.json" {
			t.Fatal("reader4 portable bundle unexpectedly contains full research JSON")
		}
	}
	reading["evidence_manifest"].(map[string]any)["manifest_hash"] = "tampered"
	if _, err := research28Bundle(body, raw, markdown); err == nil {
		t.Fatal("tampered evidence manifest accepted")
	}
}
