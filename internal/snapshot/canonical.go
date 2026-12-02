// Package snapshot implements the constrained JSON representation shared with
// Python. It deliberately does not claim to implement general RFC 8785/JCS.
package snapshot

import (
	"bytes"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"sort"
	"strconv"
	"unicode/utf8"
)

const MaxEnvelopeBytes = 32 << 20

// DecodeObject rejects duplicate keys and lossy Unicode replacement before
// decoding. Numbers remain json.Number; canonical snapshots reject them.
func DecodeObject(raw []byte) (map[string]any, error) {
	if len(raw) == 0 || len(raw) > MaxEnvelopeBytes || !utf8.Valid(raw) {
		return nil, errors.New("invalid UTF-8 JSON size")
	}
	if err := checkUnicode(raw); err != nil {
		return nil, err
	}
	d := json.NewDecoder(bytes.NewReader(raw))
	d.UseNumber()
	v, err := decodeValue(d, 0)
	if err != nil {
		return nil, err
	}
	if _, err := d.Token(); err != io.EOF {
		return nil, errors.New("expected one JSON object")
	}
	obj, ok := v.(map[string]any)
	if !ok {
		return nil, errors.New("expected JSON object")
	}
	return obj, nil
}

func decodeValue(d *json.Decoder, depth int) (any, error) {
	if depth > 64 {
		return nil, errors.New("JSON nesting exceeds limit")
	}
	t, err := d.Token()
	if err != nil {
		return nil, err
	}
	if t == json.Delim('{') {
		m := map[string]any{}
		for d.More() {
			k, err := d.Token()
			if err != nil {
				return nil, err
			}
			key, ok := k.(string)
			if !ok {
				return nil, errors.New("invalid key")
			}
			if _, exists := m[key]; exists {
				return nil, errors.New("duplicate JSON key")
			}
			v, err := decodeValue(d, depth+1)
			if err != nil {
				return nil, err
			}
			m[key] = v
		}
		end, err := d.Token()
		if err != nil || end != json.Delim('}') {
			return nil, errors.New("invalid JSON object ending")
		}
		return m, nil
	}
	if t == json.Delim('[') {
		a := []any{}
		for d.More() {
			v, err := decodeValue(d, depth+1)
			if err != nil {
				return nil, err
			}
			a = append(a, v)
		}
		end, err := d.Token()
		if err != nil || end != json.Delim(']') {
			return nil, errors.New("invalid JSON array ending")
		}
		return a, nil
	}
	if _, ok := t.(json.Delim); ok {
		return nil, errors.New("unexpected JSON delimiter")
	}
	return t, nil
}

// encoding/json replaces unpaired escaped surrogates with U+FFFD, which could
// silently change a hashed document. Validate string escape pairs first.
func checkUnicode(raw []byte) error {
	inString := false
	for i := 0; i < len(raw); i++ {
		if raw[i] == '"' {
			inString = !inString
			continue
		}
		if !inString || raw[i] != '\\' {
			continue
		}
		i++
		if i >= len(raw) {
			return errors.New("incomplete escape")
		}
		if raw[i] != 'u' {
			continue
		}
		if i+4 >= len(raw) {
			return errors.New("incomplete unicode escape")
		}
		n, err := strconv.ParseUint(string(raw[i+1:i+5]), 16, 16)
		if err != nil {
			return err
		}
		i += 4
		if n >= 0xDC00 && n <= 0xDFFF {
			return errors.New("unpaired low surrogate")
		}
		if n >= 0xD800 && n <= 0xDBFF {
			if i+6 >= len(raw) || raw[i+1] != '\\' || raw[i+2] != 'u' {
				return errors.New("unpaired high surrogate")
			}
			low, err := strconv.ParseUint(string(raw[i+3:i+7]), 16, 16)
			if err != nil || low < 0xDC00 || low > 0xDFFF {
				return errors.New("unpaired high surrogate")
			}
			i += 6
		}
	}
	return nil
}

func Canonical(v any) ([]byte, error) {
	var out bytes.Buffer
	if err := writeCanonical(&out, v, 0); err != nil {
		return nil, err
	}
	return out.Bytes(), nil
}

func writeCanonical(out *bytes.Buffer, v any, depth int) error {
	if depth > 64 {
		return errors.New("canonical nesting exceeds limit")
	}
	switch value := v.(type) {
	case nil:
		out.WriteString("null")
	case string:
		if !utf8.ValidString(value) {
			return errors.New("invalid UTF-8 string")
		}
		quote(out, value)
	case map[string]any:
		keys := make([]string, 0, len(value))
		for k := range value {
			for _, r := range k {
				if r < 32 || r > 126 {
					return errors.New("canonical keys must be printable ASCII")
				}
			}
			keys = append(keys, k)
		}
		sort.Strings(keys)
		out.WriteByte('{')
		for i, k := range keys {
			if i > 0 {
				out.WriteByte(',')
			}
			quote(out, k)
			out.WriteByte(':')
			if err := writeCanonical(out, value[k], depth+1); err != nil {
				return err
			}
		}
		out.WriteByte('}')
	default:
		return fmt.Errorf("canonical value type %T is forbidden", v)
	}
	return nil
}

func quote(out *bytes.Buffer, value string) {
	out.WriteByte('"')
	for _, r := range value {
		switch r {
		case '"':
			out.WriteString(`\"`)
		case '\\':
			out.WriteString(`\\`)
		case '\b':
			out.WriteString(`\b`)
		case '\f':
			out.WriteString(`\f`)
		case '\n':
			out.WriteString(`\n`)
		case '\r':
			out.WriteString(`\r`)
		case '\t':
			out.WriteString(`\t`)
		default:
			if r < 32 {
				fmt.Fprintf(out, `\u%04x`, r)
			} else {
				out.WriteRune(r)
			}
		}
	}
	out.WriteByte('"')
}

func Digest(raw []byte) string { sum := sha256.Sum256(raw); return hex.EncodeToString(sum[:]) }

func Hash(v any) (string, error) {
	raw, err := Canonical(v)
	if err != nil {
		return "", err
	}
	return Digest(raw), nil
}

// EffectiveProjection excludes volatile identities and provenance, but retains
// missing reasons and all accounting comparability metadata.
func EffectiveProjection(s map[string]any) (map[string]any, error) {
	result := map[string]any{"source_mode": s["source_mode"], "company": s["company"]}
	for _, key := range []string{"current", "previous"} {
		bundle, ok := s[key].(map[string]any)
		if !ok {
			return nil, errors.New("missing financial bundle")
		}
		copyBundle := map[string]any{}
		for _, k := range []string{"period", "currency", "amount_unit", "consolidation", "flow_basis"} {
			copyBundle[k] = bundle[k]
		}
		fields, ok := bundle["fields"].(map[string]any)
		if !ok {
			return nil, errors.New("missing fields")
		}
		copyFields := map[string]any{}
		for name, value := range fields {
			f, ok := value.(map[string]any)
			if !ok {
				return nil, errors.New("invalid field")
			}
			copyFields[name] = map[string]any{"value_decimal": f["value_decimal"], "missing_reason": f["missing_reason"]}
		}
		copyBundle["fields"] = copyFields
		result[key] = copyBundle
	}
	return result, nil
}
