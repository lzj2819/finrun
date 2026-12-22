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

func readingFixture(t *testing.T, market string) (map[string]any, []byte, []byte) {
	t.Helper()
	const name = "report-b28-offline-20261025T104531Z"
	if !hasLegacyArchive(t, name) {
		sample := exportVectors(t).Reader1[market]
		return decodeExport(t, sample.Report, []byte(sample.Markdown))
	}
	base := filepath.Join("..", "..", "artifacts", "validation", name, "reports-final")
	raw, err := os.ReadFile(filepath.Join(base, market+"-report.json"))
	if err != nil {
		t.Fatal(err)
	}
	md, err := os.ReadFile(filepath.Join(base, market+"-report.md"))
	if err != nil {
		t.Fatal(err)
	}
	return decodeExport(t, raw, md)
}

func TestResearch28BundleBindsFrozenJSONAndExactMarkdown(t *testing.T) {
	for _, market := range []string{"CN", "HK", "US"} {
		body, raw, md := readingFixture(t, market)
		zipped, err := research28Bundle(body, raw, md)
		if err != nil {
			t.Fatal(market, err)
		}
		again, err := research28Bundle(body, raw, md)
		if err != nil || !bytes.Equal(zipped, again) {
			t.Fatal("non-repeatable bundle", err)
		}
		archive, err := zip.NewReader(bytes.NewReader(zipped), int64(len(zipped)))
		if err != nil {
			t.Fatal(err)
		}
		found := map[string][]byte{}
		for _, file := range archive.File {
			reader, err := file.Open()
			if err != nil {
				t.Fatal(err)
			}
			data, err := io.ReadAll(reader)
			reader.Close()
			if err != nil {
				t.Fatal(err)
			}
			found[file.Name] = data
		}
		if !bytes.Equal(found["report.md"], md) || !bytes.Equal(found["report.json"], raw) {
			t.Fatal("different report in bundle")
		}
		charts := body["reading"].(map[string]any)["charts"].([]any)
		for _, value := range charts {
			chart := value.(map[string]any)
			if !bytes.Equal(found[str(chart, "asset_name")], []byte(str(chart, "svg"))) {
				t.Fatal("chart drift")
			}
		}
	}
}

func TestResearch28BundleRejectsForeignParentAndTraversal(t *testing.T) {
	for _, mode := range []string{"snapshot", "parent", "content", "path"} {
		body, raw, md := readingFixture(t, "CN")
		reading := body["reading"].(map[string]any)
		switch mode {
		case "snapshot":
			reading["snapshot_hash"] = "foreign"
		case "parent":
			reading["source_report_hash"] = "foreign"
		case "content":
			reading["highlights"] = []any{}
		case "path":
			chart := reading["charts"].([]any)[0].(map[string]any)
			chart["asset_name"] = "../outside.svg"
			projection := map[string]any{}
			for k, v := range reading {
				if k != "content_hash" {
					projection[k] = v
				}
			}
			hash, err := agentHash(projection)
			if err != nil {
				t.Fatal(err)
			}
			reading["content_hash"] = hash
		}
		if _, err := research28Bundle(body, raw, md); err == nil {
			t.Fatal("accepted", mode)
		}
	}
}

// Hash binding (附I #1): a 3.0 report carrying markdown_sha256 verifies by
// bytes with no runtime re-render; a wrong digest fails closed; old reports
// without the field keep the re-render comparison.
func TestResearch28BundleMarkdownHashBinding(t *testing.T) {
	sample := exportVectors(t).Reader3
	checkMarkdownBinding(t, sample.Report, []byte(sample.Markdown))
	const name = "agent-a28-reading3-live-20261026T083756Z-132e59"
	if !hasLegacyArchive(t, name) {
		return
	}
	base := filepath.Join("..", "..", "artifacts", "validation", name, "reader-preview")
	raw, err := os.ReadFile(filepath.Join(base, "CN-report.json"))
	if err != nil {
		t.Fatal(err)
	}
	md, err := os.ReadFile(filepath.Join(base, "CN-report.md"))
	if err != nil {
		t.Fatal(err)
	}
	checkMarkdownBinding(t, raw, md)
}

func checkMarkdownBinding(t *testing.T, raw, md []byte) {
	t.Helper()
	body, _, _ := decodeExport(t, raw, md)
	bound := map[string]any{}
	for k, v := range body {
		bound[k] = v
	}
	bound["markdown_sha256"] = snapshot.Digest(md)
	if _, err := research28Bundle(bound, raw, md); err != nil {
		t.Fatal("valid binding rejected", err)
	}
	bound["markdown_sha256"] = snapshot.Digest([]byte("tampered"))
	if _, err := research28Bundle(bound, raw, md); err == nil {
		t.Fatal("tampered markdown accepted")
	}
	delete(bound, "markdown_sha256")
	if _, err := research28Bundle(bound, raw, md); err != nil {
		t.Fatal("legacy fallback rejected", err)
	}
}
