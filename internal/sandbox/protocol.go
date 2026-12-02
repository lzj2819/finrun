package sandbox

import (
	"bytes"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"unicode/utf8"
)

type identity struct {
	SchemaVersion string `json:"schema_version"`
	ToolName      string `json:"tool_name"`
	CallID        string `json:"call_id"`
	InputHash     string `json:"input_hash"`
}

func prepareInput(raw []byte, toolName string) ([]byte, identity, error) {
	limit := MaxJSONBytes
	version := "0.1.0"
	if historyTool(toolName) {
		limit = 2 << 20
		version = "history-tool.1.0"
	}
	if investigationTool(toolName) {
		limit, version = 16<<20, "investigation-effect.1"
	}
	if researchTool(toolName) {
		version = "research-effect.2.0"
	}
	if research21Tool(toolName) {
		version = "research-effect.2.1"
	}
	if research22Tool(toolName) {
		limit, version = 16<<20, "research-effect.2.2"
	}
	if research23Tool(toolName) {
		limit, version = 16<<20, "research-effect.2.3"
	}
	if research24Tool(toolName) {
		limit, version = 16<<20, "research-effect.2.4"
	}
	if research28Tool(toolName) {
		limit, version = 16<<20, "research-effect.2.8"
	}
	if research27Tool(toolName) {
		limit, version = 16<<20, "research-effect.2.7"
	}
	if research26Tool(toolName) {
		limit, version = 16<<20, "research-effect.2.6"
	}
	if research25Tool(toolName) {
		limit, version = 16<<20, "research-effect.2.5"
	}
	if len(raw) == 0 || len(raw) > limit || !utf8.Valid(raw) {
		return nil, identity{}, errors.New("input must be nonempty UTF-8 JSON no larger than 1 MiB")
	}
	if err := singleObject(raw); err != nil {
		return nil, identity{}, fmt.Errorf("invalid input: %w", err)
	}
	var id identity
	if err := json.Unmarshal(raw, &id); err != nil {
		return nil, id, err
	}
	if id.SchemaVersion != version || id.ToolName != toolName || id.CallID == "" || !hashPattern.MatchString(id.InputHash) {
		return nil, id, errors.New("invalid schema, registered tool name, call_id, or input_hash")
	}
	var compact bytes.Buffer
	if err := json.Compact(&compact, raw); err != nil {
		return nil, id, err
	}
	if compact.Len()+1 > limit {
		return nil, id, errors.New("newline-framed input exceeds 1 MiB")
	}
	return append(compact.Bytes(), '\n'), id, nil
}

func singleObject(raw []byte) error {
	if !utf8.Valid(raw) {
		return errors.New("JSON is not valid UTF-8")
	}
	d := json.NewDecoder(bytes.NewReader(raw))
	d.UseNumber()
	first, err := d.Token()
	if err != nil {
		return err
	}
	if first != json.Delim('{') {
		return errors.New("JSON must be an object")
	}
	if err := uniqueValue(d, first); err != nil {
		return err
	}
	if _, err := d.Token(); !errors.Is(err, io.EOF) {
		return errors.New("expected exactly one JSON object")
	}
	return nil
}

// encoding/json normally accepts duplicate object keys. The cross-language
// contract rejects them at every nesting level instead of silently overwriting.
func uniqueValue(d *json.Decoder, value json.Token) error {
	delim, composite := value.(json.Delim)
	if !composite {
		return nil
	}
	switch delim {
	case '{':
		seen := map[string]bool{}
		for d.More() {
			token, err := d.Token()
			if err != nil {
				return err
			}
			key, ok := token.(string)
			if !ok {
				return errors.New("object key must be a string")
			}
			if seen[key] {
				return fmt.Errorf("duplicate JSON key %q", key)
			}
			seen[key] = true
			token, err = d.Token()
			if err != nil {
				return err
			}
			if err := uniqueValue(d, token); err != nil {
				return err
			}
		}
	case '[':
		for d.More() {
			token, err := d.Token()
			if err != nil {
				return err
			}
			if err := uniqueValue(d, token); err != nil {
				return err
			}
		}
	default:
		return errors.New("unexpected JSON delimiter")
	}
	closing, err := d.Token()
	if err != nil {
		return err
	}
	if delim == '{' && closing != json.Delim('}') || delim == '[' && closing != json.Delim(']') {
		return errors.New("unclosed JSON value")
	}
	return nil
}

func validateOutput(raw []byte, expected identity) error {
	if err := singleObject(raw); err != nil {
		return fmt.Errorf("invalid tool JSON: %w", err)
	}
	var fields map[string]json.RawMessage
	if err := json.Unmarshal(raw, &fields); err != nil {
		return err
	}
	allowed := map[string]bool{"schema_version": true, "tool_name": true, "call_id": true, "input_hash": true, "status": true, "result": true, "error": true}
	for key := range fields {
		if !allowed[key] {
			return fmt.Errorf("unexpected result envelope key %q", key)
		}
	}
	var id identity
	if err := json.Unmarshal(raw, &id); err != nil {
		return err
	}
	var status string
	if err := json.Unmarshal(fields["status"], &status); err != nil {
		return errors.New("tool result has no valid status")
	}
	if status == "error" {
		if _, present := fields["result"]; present {
			return errors.New("tool error contains a result")
		}
		var failure struct {
			Code    string `json:"code"`
			Message string `json:"message"`
		}
		if err := json.Unmarshal(fields["error"], &failure); err != nil || failure.Code == "" {
			return errors.New("invalid tool error envelope")
		}
		// Error envelopes are diagnostics, including malformed-request failures;
		// they are never accepted as verified tool results.
		return fmt.Errorf("tool returned error %s", failure.Code)
	}
	if status != "ok" {
		return errors.New("unexpected tool status")
	}
	if id != expected {
		return errors.New("tool response identity does not match its request")
	}
	if _, present := fields["error"]; present {
		return errors.New("successful result contains an error")
	}
	if err := singleObject(fields["result"]); err != nil {
		return errors.New("successful tool result must contain a result object")
	}
	return nil
}
