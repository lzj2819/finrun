package runtimeapp

import (
	"archive/zip"
	"bytes"
	"crypto/sha256"
	"encoding/hex"
	"errors"
	"regexp"
	"sort"
	"time"
)

// The owner/run lookup happens before this function; it cannot fetch arbitrary artifacts.
func research28Bundle(body map[string]any, rawJSON, markdown []byte) ([]byte, error) {
	reading, ok := body["reading"].(map[string]any)
	readerV3 := str(reading, "schema_version") == "research-reading.3.0" || str(reading, "schema_version") == "research-reading.4.0" || str(reading, "schema_version") == "research-reading.5.0"
	readerV2 := str(reading, "schema_version") == "research-reading.2.0" || readerV3
	if !ok || str(body, "schema_version") != "history-report.2.8" || (!readerV2 && str(reading, "schema_version") != "research-reading.1.0") || str(reading, "snapshot_hash") != str(body, "input_hash") {
		return nil, errors.New("invalid bound reading")
	}
	if err := verifyReadingHashes(body, reading); err != nil {
		return nil, err
	}
	charts, ok := reading["charts"].([]any)
	if !ok || len(charts) > 6 {
		return nil, errors.New("invalid charts")
	}
	entries := map[string][]byte{"report.json": rawJSON, "report.md": markdown}
	if readerV2 {
		delete(entries, "report.json")
		// Hash binding (附I #1): a 3.0 report that recorded its Markdown
		// digest is verified by bytes; no runtime re-render. Older reports
		// without the field keep the independent re-render comparison.
		if readerV3 {
			if pinned := str(body, "markdown_sha256"); pinned != "" {
				sum := sha256.Sum256(markdown)
				if hex.EncodeToString(sum[:]) != pinned {
					return nil, errors.New("markdown hash binding mismatch")
				}
			} else {
				expected, renderErr := researchReader3Markdown(reading)
				if renderErr != nil || !bytes.Equal(markdown, []byte(expected)) {
					return nil, errors.New("reader markdown mismatch")
				}
			}
		} else {
			expected, renderErr := researchReaderMarkdown(reading)
			if renderErr != nil || !bytes.Equal(markdown, []byte(expected)) {
				return nil, errors.New("reader markdown mismatch")
			}
		}
	}
	for _, v := range charts {
		chart, ok := v.(map[string]any)
		if !ok {
			return nil, errors.New("invalid chart")
		}
		name, svg := str(chart, "asset_name"), str(chart, "svg")
		expectedSHA := str(chart, "svg_sha256")
		pattern := `^charts/chart_[a-f0-9]{16}\.svg$`
		if readerV2 {
			name, svg, expectedSHA = str(chart, "mobile_asset_name"), str(chart, "mobile_svg"), str(chart, "mobile_svg_sha256")
			pattern = `^charts/chart_[a-f0-9]{16}-mobile\.svg$`
		}
		digest := sha256.Sum256([]byte(svg))
		if !regexp.MustCompile(pattern).MatchString(name) || len(svg) > 256<<10 || hex.EncodeToString(digest[:]) != expectedSHA || entries[name] != nil {
			return nil, errors.New("invalid chart asset")
		}
		entries[name] = []byte(svg)
	}
	return readingArchive(entries)
}

func verifyReadingHashes(body, reading map[string]any) error {
	projection := map[string]any{}
	for k, v := range reading {
		if k != "content_hash" {
			projection[k] = v
		}
	}
	hash, err := agentHash(projection)
	if err != nil || hash != str(reading, "content_hash") {
		return errors.New("reading content mismatch")
	}
	core := map[string]any{}
	for k, v := range body {
		// markdown_sha256 is written after the reading tree is built, so it
		// never participated in the frozen source_report_hash; exclude it
		// exactly like published_at (附I #1 hash binding).
		if k != "reading" && k != "published_at" && k != "markdown_sha256" {
			core[k] = v
		}
	}
	core["formal_report"], core["status"] = false, "validated_candidate"
	hash, err = agentHash(core)
	if err != nil || hash != str(reading, "source_report_hash") {
		return errors.New("reading parent mismatch")
	}
	research, ok := body["research"].(map[string]any)
	if !ok {
		return errors.New("missing research")
	}
	hash, err = agentHash(research["analyst"])
	if err != nil || hash != str(reading, "findings_hash") {
		return errors.New("reading findings mismatch")
	}
	return nil
}

func readingArchive(entries map[string][]byte) ([]byte, error) {
	var out bytes.Buffer
	writer := zip.NewWriter(&out)
	names := make([]string, 0, len(entries))
	for name := range entries {
		names = append(names, name)
	}
	sort.Strings(names)
	for _, name := range names {
		header := &zip.FileHeader{Name: name, Method: zip.Store}
		header.SetModTime(time.Date(1980, 1, 1, 0, 0, 0, 0, time.UTC))
		file, err := writer.CreateHeader(header)
		if err != nil {
			return nil, err
		}
		if _, err = file.Write(entries[name]); err != nil {
			return nil, err
		}
	}
	if err := writer.Close(); err != nil {
		return nil, err
	}
	if out.Len() > 4<<20 {
		return nil, errors.New("reading bundle exceeds export bound")
	}
	return out.Bytes(), nil
}
