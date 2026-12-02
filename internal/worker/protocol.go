package worker

import (
	"bytes"
	"encoding/binary"
	"encoding/json"
	"errors"
	"io"
	"regexp"
)

const MaxOutputBytes = 128 * 1024

var ErrOutputLimit = errors.New("worker combined output exceeds 128 KiB")

type streamOutput struct {
	stdout, stderr []byte
	err            error
}

// Parse the Docker multiplex headers before allocating any frame payload.
// The trusted driver's total output is tiny; frame lengths cannot bypass this cap.
func collect(source io.Reader) streamOutput {
	var stdout, stderr bytes.Buffer
	budget := uint32(MaxOutputBytes)
	for {
		var header [8]byte
		_, err := io.ReadFull(source, header[:])
		if err == io.EOF {
			return streamOutput{stdout.Bytes(), stderr.Bytes(), nil}
		}
		if err != nil {
			return streamOutput{stdout.Bytes(), stderr.Bytes(), err}
		}
		if (header[0] != 1 && header[0] != 2) || header[1] != 0 || header[2] != 0 || header[3] != 0 {
			return streamOutput{stdout.Bytes(), stderr.Bytes(), errors.New("invalid worker Docker frame")}
		}
		length := binary.BigEndian.Uint32(header[4:])
		if length > budget {
			return streamOutput{stdout.Bytes(), stderr.Bytes(), ErrOutputLimit}
		}
		budget -= length
		var writer io.Writer = &stdout
		if header[0] == 2 {
			writer = &stderr
		}
		if _, err := io.CopyN(writer, source, int64(length)); err != nil {
			return streamOutput{stdout.Bytes(), stderr.Bytes(), err}
		}
	}
}

func validateSummary(raw []byte, intent Intent, protocol ...int) error {
	protocolVersion := 0
	if len(protocol) == 1 {
		protocolVersion = protocol[0]
	}
	// Explicit top-level duplicate rejection guarantees one JSON object. All
	// accepted fields are checked scalar values; nested objects cannot be refs.
	decoder := json.NewDecoder(bytes.NewReader(raw))
	token, err := decoder.Token()
	if err != nil || token != json.Delim('{') {
		return errors.New("worker summary must be an object")
	}
	fields := map[string]json.RawMessage{}
	for decoder.More() {
		key, err := decoder.Token()
		if err != nil {
			return errors.New("invalid worker summary")
		}
		name, ok := key.(string)
		if !ok {
			return errors.New("invalid worker summary key")
		}
		if _, exists := fields[name]; exists {
			return errors.New("duplicate worker summary key")
		}
		var value json.RawMessage
		if decoder.Decode(&value) != nil {
			return errors.New("invalid worker summary value")
		}
		fields[name] = value
	}
	if _, err = decoder.Token(); err != nil {
		return errors.New("invalid worker summary ending")
	}
	if _, err = decoder.Token(); err != io.EOF {
		return errors.New("multiple worker summaries")
	}
	if len(fields) != 7 {
		return errors.New("invalid worker summary fields")
	}
	for _, key := range []string{"protocol_version", "run_id", "attempt_id", "status", "snapshot_id", "snapshot_hash", "metrics_ref"} {
		if _, present := fields[key]; !present {
			return errors.New("invalid worker summary fields")
		}
		if key != "protocol_version" {
			var scalar any
			if json.Unmarshal(fields[key], &scalar) != nil {
				return errors.New("invalid worker summary scalar")
			}
			if _, ok := scalar.(string); !ok {
				return errors.New("invalid worker summary scalar")
			}
		}
	}
	var version int
	if json.Unmarshal(fields["protocol_version"], &version) != nil || (version != 1 && version != 3 && version != 5) {
		return errors.New("invalid worker summary version")
	}
	read := func(key string) string { var result string; _ = json.Unmarshal(fields[key], &result); return result }
	if read("run_id") != intent.RunID || read("attempt_id") != intent.AttemptID {
		return errors.New("worker summary identity or references differ")
	}
	validSnapshot := identifier.MatchString(read("snapshot_id")) && regexp.MustCompile(`^[a-f0-9]{64}$`).MatchString(read("snapshot_hash"))
	validMetrics := regexp.MustCompile(`^[A-Za-z0-9][A-Za-z0-9_./:-]{0,255}$`).MatchString(read("metrics_ref"))
	if intent.PipelineKind == "history_check" {
		if version != 5 || read("status") != "history_check_ready" || !validSnapshot || !validMetrics {
			return errors.New("invalid history check summary")
		}
		return nil
	}
	if intent.PipelineKind == "history_view" {
		if version != 3 || read("status") != "history_ready" || !validSnapshot || read("metrics_ref") != "" {
			return errors.New("invalid data-only worker summary")
		}
		return nil
	}
	if version != 1 {
		return errors.New("history summary used for legacy/analysis worker")
	}
	if read("status") == "paused" {
		emptySnapshot := read("snapshot_id") == "" && read("snapshot_hash") == ""
		if (!emptySnapshot && !validSnapshot) || (read("metrics_ref") != "" && (!validSnapshot || !validMetrics)) {
			return errors.New("invalid paused summary references")
		}
		return nil
	}
	if read("status") != "candidate_submitted" || !validSnapshot || (!validMetrics && !(protocolVersion == 15 && read("metrics_ref") == "")) {
		return errors.New("worker summary identity or references differ")
	}
	return nil
}
