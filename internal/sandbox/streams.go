package sandbox

import (
	"bytes"
	"encoding/binary"
	"errors"
	"fmt"
	"io"

	"github.com/moby/moby/api/pkg/stdcopy"
)

const MaxJSONBytes = 1 << 20

var ErrOutputLimit = errors.New("tool stdout and stderr exceed the combined 1 MiB limit")

// checkedFrames rejects oversized frames before StdCopy sees their length header.
// StdCopy otherwise allocates according to the header before calling its writers.
type checkedFrames struct {
	source       io.Reader
	header       [8]byte
	headerOffset int
	payload      uint32
	budget       uint64
	needHeader   bool
}

func (r *checkedFrames) Read(p []byte) (int, error) {
	if len(p) == 0 {
		return 0, nil
	}
	if r.needHeader {
		if _, err := io.ReadFull(r.source, r.header[:]); err != nil {
			return 0, err
		}
		if r.header[1] != 0 || r.header[2] != 0 || r.header[3] != 0 {
			return 0, errors.New("invalid Docker stream header")
		}
		if r.header[0] > byte(stdcopy.Systemerr) {
			return 0, fmt.Errorf("unknown Docker stream %d", r.header[0])
		}
		length := binary.BigEndian.Uint32(r.header[4:])
		if uint64(length) > r.budget {
			return 0, ErrOutputLimit
		}
		r.budget -= uint64(length)
		r.payload, r.headerOffset, r.needHeader = length, 0, false
	}
	if r.headerOffset < len(r.header) {
		n := copy(p, r.header[r.headerOffset:])
		r.headerOffset += n
		if r.headerOffset == len(r.header) && r.payload == 0 {
			r.needHeader = true
		}
		return n, nil
	}
	if uint32(len(p)) > r.payload {
		p = p[:int(r.payload)]
	}
	n, err := r.source.Read(p)
	r.payload -= uint32(n)
	if r.payload == 0 {
		r.needHeader = true
		// A reader may return the last complete payload together with EOF. Give
		// StdCopy the bytes first; a subsequent header read reports clean EOF.
		if n > 0 && errors.Is(err, io.EOF) {
			err = nil
		}
	} else if errors.Is(err, io.EOF) {
		err = io.ErrUnexpectedEOF
	}
	return n, err
}

type streamOutput struct {
	stdout []byte
	stderr []byte
	err    error
}

func collectOutput(source io.Reader) streamOutput {
	return collectOutputLimit(source, MaxJSONBytes)
}
func collectOutputLimit(source io.Reader, limit uint64) streamOutput {
	var stdout, stderr bytes.Buffer
	guard := &checkedFrames{source: source, needHeader: true, budget: limit}
	_, err := stdcopy.StdCopy(&stdout, &stderr, guard)
	return streamOutput{stdout.Bytes(), stderr.Bytes(), err}
}
