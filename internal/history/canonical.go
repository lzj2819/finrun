// Package history validates the separate native-currency historical contract.
// It never relaxes the legacy snapshot representation.
package history

import (
	"bytes"
	"encoding/json"
	"errors"
	"fmt"
	"regexp"
	"sort"
	"strconv"

	"finrun/internal/snapshot"
)

var integer = regexp.MustCompile(`^-?(0|[1-9][0-9]*)$`)

// Canonical matches history_model.json_bytes: sorted UTF-8 keys, compact JSON,
// unescaped Unicode, exact integers, and no binary floating-point amounts.
func Canonical(v any) ([]byte, error) {
	var b bytes.Buffer
	if err := canonical(&b, v, 0); err != nil {
		return nil, err
	}
	return b.Bytes(), nil
}

func canonical(b *bytes.Buffer, v any, depth int) error {
	if depth > 64 {
		return errors.New("history JSON nesting exceeds limit")
	}
	switch x := v.(type) {
	case nil:
		b.WriteString("null")
	case bool:
		b.WriteString(strconv.FormatBool(x))
	case string:
		raw, err := snapshot.Canonical(x)
		if err != nil {
			return err
		}
		b.Write(raw)
	case json.Number:
		if !integer.MatchString(string(x)) {
			return errors.New("history metadata requires exact JSON integers")
		}
		b.WriteString(string(x))
	case int:
		b.WriteString(strconv.Itoa(x))
	case int64:
		b.WriteString(strconv.FormatInt(x, 10))
	case []any:
		b.WriteByte('[')
		for i, item := range x {
			if i > 0 {
				b.WriteByte(',')
			}
			if err := canonical(b, item, depth+1); err != nil {
				return err
			}
		}
		b.WriteByte(']')
	case map[string]any:
		keys := make([]string, 0, len(x))
		for k := range x {
			keys = append(keys, k)
		}
		sort.Strings(keys)
		b.WriteByte('{')
		for i, k := range keys {
			if i > 0 {
				b.WriteByte(',')
			}
			if err := canonical(b, k, depth+1); err != nil {
				return err
			}
			b.WriteByte(':')
			if err := canonical(b, x[k], depth+1); err != nil {
				return err
			}
		}
		b.WriteByte('}')
	default:
		return fmt.Errorf("unsupported history canonical type %T", v)
	}
	return nil
}

func Hash(v any) (string, error) {
	raw, err := Canonical(v)
	if err != nil {
		return "", err
	}
	return snapshot.Digest(raw), nil
}
