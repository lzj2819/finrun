package sandbox

import (
	"bytes"
	"encoding/binary"
	"errors"
	"io"
	"strings"
	"testing"
)

func frame(stream byte, payload string) []byte {
	header := make([]byte, 8)
	header[0] = stream
	binary.BigEndian.PutUint32(header[4:], uint32(len(payload)))
	return append(header, payload...)
}

func TestCollectOutputSeparatesStreams(t *testing.T) {
	stream := append(frame(1, `{"status":"ok"}`), frame(2, "diagnostic\n")...)
	got := collectOutput(bytes.NewReader(stream))
	if got.err != nil || string(got.stdout) != `{"status":"ok"}` || string(got.stderr) != "diagnostic\n" {
		t.Fatalf("unexpected streams: %+v", got)
	}
}

type eofWithFinalBytes struct{ remaining []byte }

func (r *eofWithFinalBytes) Read(p []byte) (int, error) {
	if len(r.remaining) == 0 {
		return 0, io.EOF
	}
	n := copy(p, r.remaining)
	r.remaining = r.remaining[n:]
	if len(r.remaining) == 0 {
		return n, io.EOF
	}
	return n, nil
}

func TestCollectOutputAcceptsCompletePayloadWithEOF(t *testing.T) {
	reader := &eofWithFinalBytes{remaining: frame(1, "last payload")}
	got := collectOutput(reader)
	if got.err != nil || string(got.stdout) != "last payload" {
		t.Fatalf("lost last payload: %+v", got)
	}
}

func TestCollectOutputRejectsFrameAndCombinedLimit(t *testing.T) {
	header := frame(1, "")
	binary.BigEndian.PutUint32(header[4:], ^uint32(0))
	if got := collectOutput(bytes.NewReader(header)); !errors.Is(got.err, ErrOutputLimit) {
		t.Fatalf("oversized header: %v", got.err)
	}
	stream := append(frame(1, strings.Repeat("a", MaxJSONBytes)), frame(2, "x")...)
	if got := collectOutput(bytes.NewReader(stream)); !errors.Is(got.err, ErrOutputLimit) {
		t.Fatalf("combined limit: %v", got.err)
	}
	if got := collectOutput(bytes.NewReader(frame(2, strings.Repeat("a", MaxJSONBytes)))); got.err != nil || len(got.stderr) != MaxJSONBytes {
		t.Fatalf("exact limit: %v", got.err)
	}
}

func TestCollectOutputRejectsTruncationAndUnknownStream(t *testing.T) {
	cases := []struct {
		name     string
		input    []byte
		expected error
	}{
		{"header", []byte{1, 0, 0}, io.ErrUnexpectedEOF},
		{"payload", frame(1, "abc")[:9], io.ErrUnexpectedEOF},
		{"unknown_stream", frame(9, "x"), nil},
		{"daemon_error", frame(3, "engine failure"), nil},
	}
	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			got := collectOutput(bytes.NewReader(tc.input))
			if got.err == nil || tc.expected != nil && !errors.Is(got.err, tc.expected) {
				t.Fatalf("expected rejected stream, got %v", got.err)
			}
		})
	}
}
