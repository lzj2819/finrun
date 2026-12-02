package runtimeapp

import (
	"archive/zip"
	"bytes"
	"crypto/sha256"
	"encoding/hex"
	"io"
	"os"
	"path/filepath"
	"testing"

	"finrun/internal/snapshot"
)

func reader2Fixture(t *testing.T) (map[string]any, []byte) {
	body, _, _ := readingFixture(t, "CN")
	r := body["reading"].(map[string]any)
	r["schema_version"], r["policy_version"] = "research-reading.2.0", "reading-policy.2.0"
	for _, v := range r["charts"].([]any) {
		c := v.(map[string]any)
		c["mobile_asset_name"] = str(c, "asset_name")[:len(str(c, "asset_name"))-4] + "-mobile.svg"
		c["mobile_svg"] = c["svg"]
		h := sha256.Sum256([]byte(str(c, "svg")))
		c["mobile_svg_sha256"] = hex.EncodeToString(h[:])
	}
	r["reader"] = map[string]any{"title": "离线测试", "period": "2026-06-30", "provenance": "模拟模型，在线来源冻结数据。", "opening": "测试阅读内容。", "notes": "原币。", "sections": []any{map[string]any{"topic": "profitability_growth", "title": "收入与利润", "summary": "按实际期间列示。", "paragraphs": []any{"仅展示获准信息。"}, "source_statement_ids": []any{}, "chart_ids": []any{}}}}
	projection := map[string]any{}
	for k, v := range r {
		if k != "content_hash" {
			projection[k] = v
		}
	}
	hash, err := agentHash(projection)
	if err != nil {
		t.Fatal(err)
	}
	r["content_hash"] = hash
	md, err := researchReaderMarkdown(r)
	if err != nil {
		t.Fatal(err)
	}
	return body, []byte(md)
}

func TestReader2BundleOnlyMarkdownAndReaderImages(t *testing.T) {
	body, md := reader2Fixture(t)
	raw, err := research28Bundle(body, []byte("unused audit JSON"), md)
	if err != nil {
		t.Fatal(err)
	}
	z, err := zip.NewReader(bytes.NewReader(raw), int64(len(raw)))
	if err != nil {
		t.Fatal(err)
	}
	for _, f := range z.File {
		if f.Name != "report.md" && !bytes.HasSuffix([]byte(f.Name), []byte("-mobile.svg")) {
			t.Fatal("technical material in reader bundle", f.Name)
		}
	}
	if len(z.File) != 1+len(body["reading"].(map[string]any)["charts"].([]any)) {
		t.Fatal("wrong assets")
	}
}

func TestReader2ExportsRejectMismatchedContentAndMarkdown(t *testing.T) {
	for _, kind := range []string{"markdown", "content", "parent", "snapshot", "asset", "chart"} {
		t.Run(kind, func(t *testing.T) {
			body, md := reader2Fixture(t)
			r := body["reading"].(map[string]any)
			switch kind {
			case "markdown":
				md = []byte("foreign prose")
			case "content":
				r["reader"].(map[string]any)["opening"] = "foreign"
			case "parent":
				body["quality"] = "foreign"
			case "snapshot":
				r["snapshot_hash"] = "foreign"
			case "asset":
				r["charts"].([]any)[0].(map[string]any)["mobile_svg"] = "foreign"
			case "chart":
				r["reader"].(map[string]any)["sections"].([]any)[0].(map[string]any)["chart_ids"] = []any{"missing"}
			}
			if _, err := research28Bundle(body, nil, md); err == nil {
				t.Fatal("accepted", kind)
			}
		})
	}
}

func TestReader2MalformedProjectionFailsClosed(t *testing.T) {
	body, _ := reader2Fixture(t)
	r := body["reading"].(map[string]any)
	r["reader"] = nil
	if _, err := researchReaderMarkdown(r); err == nil {
		t.Fatal("accepted missing reader")
	}
}

// Explicitly opt in to fresh Python-produced files, never silently substitute a
// hand-written Go map or legacy fixture for the cross-language contract check.
func TestReader2PythonGeneratedExports(t *testing.T) {
	dir := os.Getenv("FINRUN_READER_FIXTURES")
	if dir == "" {
		t.Skip("set FINRUN_READER_FIXTURES to newly generated Python reader2 directory")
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
			if str(r, "schema_version") != "research-reading.2.0" {
				t.Fatal("requires actual version2")
			}
			md, err := os.ReadFile(filepath.Join(dir, market+"-report.md"))
			if err != nil {
				t.Fatal(err)
			}
			rebuilt, err := researchReaderMarkdown(r)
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
