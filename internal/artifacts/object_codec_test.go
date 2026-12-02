package artifacts

import (
	"bytes"
	"errors"
	"os"
	"path/filepath"
	"testing"

	"finrun/internal/snapshot"
)

func repetitiveJSON(n int) []byte {
	part := `{"period_end":"2026-06-30","value_decimal":"9007199254740993.01","currency":"CNY","source_label":"营业收入"}`
	var b bytes.Buffer
	b.WriteString(`{"schema_version":"financial-history.1.0","periods":[`)
	for i := 0; i < n; i++ {
		if i > 0 {
			b.WriteByte(',')
		}
		b.WriteString(part)
	}
	b.WriteString(`]}`)
	return b.Bytes()
}

func TestObjectsCompressOnDiskAndReadBackIdentically(t *testing.T) {
	s, err := New(t.TempDir())
	if err != nil {
		t.Fatal(err)
	}
	raw := repetitiveJSON(2000)
	if len(raw) < 64*1024 {
		t.Fatal("fixture too small to exercise compression")
	}
	ref, err := s.Put(raw)
	if err != nil {
		t.Fatal(err)
	}
	path, _ := s.objectPath(ref.SHA256)
	disk, err := os.ReadFile(path)
	if err != nil {
		t.Fatal(err)
	}
	if !isCompressedObject(disk) {
		t.Fatal("compressible object stored raw")
	}
	if len(disk) >= len(raw) {
		t.Fatal("compression did not shrink the object")
	}
	back, err := s.Get(ref)
	if err != nil || !bytes.Equal(back, raw) {
		t.Fatal("roundtrip changed content", err)
	}
	// Same logical content must not conflict or rewrite.
	if _, err = s.Put(raw); err != nil {
		t.Fatal(err)
	}
}

func TestLegacyRawObjectsRemainReadable(t *testing.T) {
	root := t.TempDir()
	s, err := New(root)
	if err != nil {
		t.Fatal(err)
	}
	legacy := repetitiveJSON(200)
	digest := snapshot.Digest(legacy)
	path := filepath.Join(root, "objects", digest[:2], digest)
	if err = os.MkdirAll(filepath.Dir(path), 0700); err != nil {
		t.Fatal(err)
	}
	if err = os.WriteFile(path, legacy, 0600); err != nil {
		t.Fatal(err)
	}
	// A raw object whose bytes coincidentally start like the magic must be
	// treated as a corrupt frame, never as valid content.
	if _, err = decompressObject([]byte("FZ1\x01 too short but long enough"), 1<<20); !errors.Is(err, ErrCorrupt) {
		t.Fatal("magic-lookalike accepted", err)
	}
	back, err := s.Get(Ref{SHA256: digest, Size: len(legacy)})
	if err != nil || !bytes.Equal(back, legacy) {
		t.Fatal("legacy raw object unreadable", err)
	}
	// Re-putting identical content over a raw legacy file is a logical no-op.
	if _, err = s.Put(legacy); err != nil {
		t.Fatal(err)
	}
	if again, err := s.Get(Ref{SHA256: digest, Size: len(legacy)}); err != nil || !bytes.Equal(again, legacy) {
		t.Fatal("legacy object disturbed by re-put", err)
	}
}

func TestCorruptCompressedObjectIsRejected(t *testing.T) {
	s, err := New(t.TempDir())
	if err != nil {
		t.Fatal(err)
	}
	raw := repetitiveJSON(3000)
	ref, err := s.Put(raw)
	if err != nil {
		t.Fatal(err)
	}
	path, _ := s.objectPath(ref.SHA256)
	disk, err := os.ReadFile(path)
	if err != nil {
		t.Fatal(err)
	}
	disk[len(disk)/2] ^= 0xFF
	if err = os.WriteFile(path, disk, 0600); err != nil {
		t.Fatal(err)
	}
	if _, err = s.Get(ref); !errors.Is(err, ErrCorrupt) {
		t.Fatal("corrupt compressed object accepted", err)
	}
}

func TestQuotaChargesCompressedDiskBytes(t *testing.T) {
	store, err := newHistoryStore(t.TempDir(), HistoryQuotaBytes)
	if err != nil {
		t.Fatal(err)
	}
	frozen, err := store.FreezeHistory("owner-a", "run-a", historyFixture(t))
	if err != nil {
		t.Fatal(err)
	}
	envPath, _ := store.store.objectPath(frozen.Envelope.SHA256)
	disk, err := os.ReadFile(envPath)
	if err != nil {
		t.Fatal(err)
	}
	if !isCompressedObject(disk) {
		t.Fatal("fixture envelope not compressed")
	}
	if len(disk) >= frozen.Envelope.Size {
		t.Fatal("compression did not shrink disk usage")
	}
	used, err := store.Usage()
	if err != nil {
		t.Fatal(err)
	}
	if used >= int64(frozen.Envelope.Size)+int64(frozen.Dataset.Size)+int64(frozen.Receipt.Size) {
		t.Fatal("usage charged logical instead of disk bytes")
	}
	if _, err = store.Get(frozen.Envelope); err != nil {
		t.Fatal("frozen envelope unreadable after compression", err)
	}
}

func TestSmallAndHighEntropyObjectsRoundTrip(t *testing.T) {
	if got := compressObject([]byte("tiny")); !bytes.Equal(got, []byte("tiny")) {
		t.Fatal("tiny object compressed")
	}
	entropy := make([]byte, 4096)
	seed := []byte("finrun-object-codec-seed")
	for i := 0; i < len(entropy); i += 32 {
		seed = []byte(snapshot.Digest(seed))
		copy(entropy[i:], seed)
	}
	s, err := New(t.TempDir())
	if err != nil {
		t.Fatal(err)
	}
	ref, err := s.Put(entropy)
	if err != nil {
		t.Fatal(err)
	}
	back, err := s.Get(ref)
	if err != nil || !bytes.Equal(back, entropy) {
		t.Fatal("high-entropy object roundtrip failed", err)
	}
}
