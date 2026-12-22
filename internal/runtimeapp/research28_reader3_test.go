package runtimeapp

import (
	"archive/zip"
	"bytes"
	"finrun/internal/snapshot"
	"io"
	"os"
	"path/filepath"
	"testing"
)

// Explicitly opt in to fresh Python-produced files, never silently substitute a
// hand-written Go map or legacy fixture for the cross-language contract check.
// The default fixtures are the archived 2026-10-26 three-market reading3 live
// exports; FINRUN_READER3_FIXTURES overrides with a freshly generated set.
func TestReader3PythonGeneratedExports(t *testing.T) {
	dir := os.Getenv("FINRUN_READER3_FIXTURES")
	if dir == "" {
		defaultDir := "../../artifacts/validation/agent-a28-reading3-live-20261026T083756Z-132e59/reader-preview"
		if _, err := os.Stat(defaultDir); err == nil {
			dir = defaultDir
		} else {
			t.Skip("set FINRUN_READER3_FIXTURES to newly generated Python reader2 directory")
		}
	}
	for _, market := range []string{"CN", "HK", "US"} {
		t.Run(market, func(t *testing.T) {
			raw, err := os.ReadFile(filepath.Join(dir, market+"-report.json"))
			if err != nil {
				t.Fatal(err)
			}
			body, err := snapshot.DecodeObject(raw)
			if err != nil {
				t.Fatal(err)
			}
			r := body["reading"].(map[string]any)
			if str(r, "schema_version") != "research-reading.3.0" {
				t.Fatal("requires actual version3")
			}
			md, err := os.ReadFile(filepath.Join(dir, market+"-report.md"))
			if err != nil {
				t.Fatal(err)
			}
			rebuilt, err := researchReader3Markdown(r)
			if err != nil || !bytes.Equal(md, []byte(rebuilt)) {
				t.Fatal("Python/Go Markdown mismatch", err)
			}
			actual, err := research28Bundle(body, raw, md)
			if err != nil {
				t.Fatal(err)
			}
			python, err := os.ReadFile(filepath.Join(dir, market+"-reading.zip"))
			if err != nil {
				t.Fatal(err)
			}
			contents := func(raw []byte) map[string][]byte {
				z, err := zip.NewReader(bytes.NewReader(raw), int64(len(raw)))
				if err != nil {
					t.Fatal(err)
				}
				out := map[string][]byte{}
				for _, f := range z.File {
					stream, err := f.Open()
					if err != nil {
						t.Fatal(err)
					}
					data, err := io.ReadAll(stream)
					stream.Close()
					if err != nil {
						t.Fatal(err)
					}
					out[f.Name] = data
				}
				return out
			}
			want, got := contents(python), contents(actual)
			if len(want) != len(got) {
				t.Fatal("different ZIP entries")
			}
			for name, data := range want {
				if !bytes.Equal(data, got[name]) {
					t.Fatal("ZIP file mismatch", name)
				}
			}
		})
	}
}

func TestReader3RejectAttributeAndLinkInjection(t *testing.T) {
	sample := exportVectors(t).Reader3
	body, _, _ := decodeExport(t, sample.Report, []byte(sample.Markdown))
	r := body["reading"].(map[string]any)
	reader := r["reader"].(map[string]any)
	claim := reader["summary"].([]any)[0].(map[string]any)
	claim["evidence_anchors"] = []any{"evidence-1"}
	if _, err := researchReader3Markdown(r); err != nil {
		t.Fatal("valid anchor rejected", err)
	}
	for _, anchor := range []string{`evidence-1" onclick="alert(1)`, "../foreign", "evidence-0"} {
		claim["evidence_anchors"] = []any{anchor}
		if _, err := researchReader3Markdown(r); err == nil {
			t.Fatal("unsafe anchor accepted", anchor)
		}
	}
}
