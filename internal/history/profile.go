package history

import (
	"bytes"
	"compress/gzip"
	"errors"
	"io"

	"finrun/internal/snapshot"
)

const maxProfileBytes = 8 << 20

// The evidence store and registry keep the exact wire bytes and digest.
// Only decode the unique SEC profile, with a separate expansion ceiling.
func profileObject(r RawResponse, raw []byte) (map[string]any, error) {
	if r.Encoding == "" && r.DecodedSHA256 == "" {
		return snapshot.DecodeObject(raw)
	}
	if r.Kind != "sec_profile" || r.Encoding != "gzip" || !digestRE.MatchString(r.DecodedSHA256) {
		return nil, errors.New("unexpected metadata encoding")
	}
	reader := bytes.NewReader(raw)
	gz, err := gzip.NewReader(reader)
	if err != nil {
		return nil, err
	}
	defer gz.Close()
	gz.Multistream(false)
	plain, err := io.ReadAll(io.LimitReader(gz, maxProfileBytes+1))
	if err != nil || len(plain) > maxProfileBytes || reader.Len() != 0 || snapshot.Digest(plain) != r.DecodedSHA256 {
		return nil, errors.New("invalid or oversized SEC profile")
	}
	return snapshot.DecodeObject(plain)
}
