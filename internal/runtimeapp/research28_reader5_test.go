package runtimeapp

import (
	"archive/zip"
	"bytes"
	"os"
	"path/filepath"
	"testing"

	"finrun/internal/snapshot"
)

func TestResearchReader5ControlledCrossLanguageBundle(t *testing.T) {
	base := filepath.Join("..", "..", "contracts", "fixtures")
	raw, err := os.ReadFile(filepath.Join(base, "research-reader5-controlled.json"))
	if err != nil {
		t.Fatal(err)
	}
	markdown, err := os.ReadFile(filepath.Join(base, "research-reader5-controlled.md"))
	if err != nil {
		t.Fatal(err)
	}
	body, err := snapshot.DecodeObject(raw)
	if err != nil {
		t.Fatal(err)
	}
	reading := body["reading"].(map[string]any)
	reader := reading["reader"].(map[string]any)
	if str(reading, "schema_version") != "research-reading.5.0" || str(reader, "headline") == "" {
		t.Fatal("unexpected reading5 fixture")
	}
	if len(reader["metric_table"].([]any)) != 6 || len(reading["charts"].([]any)) != 6 {
		t.Fatal("controlled metric/chart coverage changed")
	}
	expected, err := researchReader3Markdown(reading)
	if err != nil || !bytes.Equal([]byte(expected), markdown) {
		t.Fatal("Go and Python reader5 Markdown differ", err)
	}
	zipped, err := research28Bundle(body, raw, markdown)
	if err != nil {
		t.Fatal(err)
	}
	archive, err := zip.NewReader(bytes.NewReader(zipped), int64(len(zipped)))
	if err != nil {
		t.Fatal(err)
	}
	if len(archive.File) != 7 {
		t.Fatal("reader5 bundle should contain Markdown and six chart assets")
	}
	chart := reading["charts"].([]any)[0].(map[string]any)
	chart["rows"].([]any)[0].(map[string]any)["point_hash"] = "tampered"
	if _, err := research28Bundle(body, raw, markdown); err == nil {
		t.Fatal("tampered chart point accepted")
	}
}
