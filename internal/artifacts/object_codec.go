package artifacts

import (
	"encoding/binary"

	"github.com/klauspost/compress/zstd"

	"finrun/internal/snapshot"
)

// Object files may be stored zstd-compressed. The content address and Ref.Size
// always describe the UNCOMPRESSED bytes, so digests, receipts and every
// cross-language check are unchanged by compression; old raw objects stay
// readable without migration.
//
// Layout: "FZ1" magic + 1 format byte + 8-byte big-endian uncompressed length
// + zstd frame.
const compressedHeaderLen = 12

var (
	zstdEncoder *zstd.Encoder
	zstdDecoder *zstd.Decoder
)

func init() {
	var err error
	if zstdEncoder, err = zstd.NewWriter(nil); err != nil {
		panic(err)
	}
	if zstdDecoder, err = zstd.NewReader(nil, zstd.WithDecoderMaxMemory(uint64(snapshot.MaxEnvelopeBytes))); err != nil {
		panic(err)
	}
}

func isCompressedObject(file []byte) bool {
	return len(file) >= compressedHeaderLen && file[0] == 'F' && file[1] == 'Z' && file[2] == '1' && file[3] == 1
}

func compressObject(raw []byte) []byte {
	if len(raw) < 64 {
		return raw
	}
	header := make([]byte, compressedHeaderLen)
	copy(header, "FZ1")
	header[3] = 1
	binary.BigEndian.PutUint64(header[4:], uint64(len(raw)))
	body := zstdEncoder.EncodeAll(raw, nil)
	if len(body)+compressedHeaderLen >= len(raw) {
		// Incompressible payload: storing it raw keeps reads branch-free.
		return raw
	}
	return append(header, body...)
}

func decompressObject(file []byte, max int) ([]byte, error) {
	if !isCompressedObject(file) {
		return file, nil
	}
	if len(file) > max {
		return nil, ErrCorrupt
	}
	want := binary.BigEndian.Uint64(file[4:compressedHeaderLen])
	if want > uint64(max) {
		return nil, ErrCorrupt
	}
	raw, err := zstdDecoder.DecodeAll(file[compressedHeaderLen:], nil)
	if err != nil || uint64(len(raw)) != want {
		return nil, ErrCorrupt
	}
	return raw, nil
}
