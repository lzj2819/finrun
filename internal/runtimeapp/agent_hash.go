package runtimeapp

import (
	"bytes"
	"encoding/json"
	"finrun/internal/snapshot"
	"fmt"
	"sort"
	"strings"
	"unicode/utf8"
)

// Request hashes include bounded arrays/integers unlike the string-only
// Snapshot canonical format. This matches the Python driver, never floats.
func agentHash(v any) (string, error) {
	raw, err := agentCanonical(v)
	if err != nil {
		return "", err
	}
	return snapshot.Digest(raw), nil
}

func agentCanonical(v any) ([]byte, error) {
	var out bytes.Buffer
	if e := agentJSON(&out, v, 0); e != nil {
		return nil, e
	}
	return out.Bytes(), nil
}
func agentJSON(out *bytes.Buffer, v any, depth int) error {
	if depth > 48 {
		return agentError()
	}
	switch item := v.(type) {
	case nil:
		out.WriteString("null")
	case bool:
		if item {
			out.WriteString("true")
		} else {
			out.WriteString("false")
		}
	case json.Number:
		if !regexpInteger(item.String()) {
			return agentError()
		}
		out.WriteString(item.String())
	case string:
		if !utf8.ValidString(item) {
			return agentError()
		}
		out.WriteByte('"')
		for _, r := range item {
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
	case []any:
		out.WriteByte('[')
		for n, x := range item {
			if n > 0 {
				out.WriteByte(',')
			}
			if e := agentJSON(out, x, depth+1); e != nil {
				return e
			}
		}
		out.WriteByte(']')
	case map[string]any:
		keys := make([]string, 0, len(item))
		for key := range item {
			keys = append(keys, key)
		}
		sort.Strings(keys)
		out.WriteByte('{')
		for n, key := range keys {
			if n > 0 {
				out.WriteByte(',')
			}
			if e := agentJSON(out, key, depth+1); e != nil {
				return e
			}
			out.WriteByte(':')
			if e := agentJSON(out, item[key], depth+1); e != nil {
				return e
			}
		}
		out.WriteByte('}')
	default:
		return agentError()
	}
	return nil
}
func regexpInteger(s string) bool {
	if strings.HasPrefix(s, "-") {
		s = s[1:]
	}
	if s == "" || (len(s) > 1 && s[0] == '0') {
		return false
	}
	for _, c := range s {
		if c < '0' || c > '9' {
			return false
		}
	}
	return true
}
