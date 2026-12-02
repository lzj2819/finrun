package artifacts

import (
	"errors"
	"os"
	"path/filepath"
	"testing"

	"finrun/internal/snapshot"
)

// The main store carries the primary chain's report candidates, snapshots and
// legacy receipts; it must never silently fill the disk next to the quota'd
// history store.
func TestMainStoreQuotaRejectsAndCounts(t *testing.T) {
	s, err := NewWithQuota(t.TempDir(), 16)
	if err != nil {
		t.Fatal(err)
	}
	// Two 8-byte objects exactly fill a 16-byte quota.
	ref, err := s.Put([]byte("12345678"))
	if err != nil {
		t.Fatal(err)
	}
	if _, err = s.Put([]byte("90123456")); err != nil {
		t.Fatal(err)
	}
	if _, err = s.Put([]byte("1234567")); !errors.Is(err, ErrQuota) {
		t.Fatal("quota not enforced", err)
	}
	// Identical content is never charged twice.
	if again, err := s.Put([]byte("12345678")); err != nil || again != ref {
		t.Fatal(err, again, ref)
	}
	if _, err = s.Get(ref); err != nil {
		t.Fatal(err)
	}
}

func TestMainStoreReceiptReservesObjectAndReceiptTogether(t *testing.T) {
	root := t.TempDir()
	s, err := NewWithQuota(root, 128)
	if err != nil {
		t.Fatal(err)
	}
	body := []byte("receipt-body-bytes")
	if _, err = s.Receipt("owner-a", "run-a", body); err != nil {
		t.Fatal(err)
	}
	// Receipt file + compressed object both landed.
	receiptPath := filepath.Join(root, "receipts", snapshot.Digest([]byte("owner-a")), snapshot.Digest([]byte("run-a"))+".json")
	if _, err = os.Lstat(receiptPath); err != nil {
		t.Fatal(err)
	}
	if _, err = s.Get(Ref{SHA256: snapshot.Digest(body), Size: len(body)}); err != nil {
		t.Fatal(err)
	}
	// An exact repeat neither conflicts nor double-charges.
	if _, err = s.Receipt("owner-a", "run-a", body); err != nil {
		t.Fatal(err)
	}
}

// A quota'd main store and the history store beneath it use separate lock
// files and never contend or double-count.
func TestMainAndHistoryStoresLockIndependently(t *testing.T) {
	root := t.TempDir()
	main, err := NewWithQuota(root, 1<<20)
	if err != nil {
		t.Fatal(err)
	}
	history, err := main.History()
	if err != nil {
		t.Fatal(err)
	}
	if main.Usage(); err != nil {
		t.Fatal(err)
	}
	historyUsed, err := history.Usage()
	if err != nil || historyUsed != 0 {
		t.Fatal(err, historyUsed)
	}
	if _, err = main.Put([]byte("main object")); err != nil {
		t.Fatal(err)
	}
	if _, err = history.Put([]byte("history object")); err != nil {
		t.Fatal(err)
	}
	mainUsed, err := main.Usage()
	if err != nil || mainUsed != int64(len("main object")) {
		t.Fatal("history bytes leaked into the main quota", mainUsed, err)
	}
}

// Unlimited stores (tests, embedding) keep the historical behavior.
func TestUnlimitedStoreSkipsQuotaLock(t *testing.T) {
	s, err := New(t.TempDir())
	if err != nil {
		t.Fatal(err)
	}
	if s.Quota() != 0 {
		t.Fatal(s.Quota())
	}
	if _, err = s.Put(make([]byte, 4096)); err != nil {
		t.Fatal(err)
	}
	if _, err = os.Lstat(filepath.Join(s.root, ".quota.lock")); !errors.Is(err, os.ErrNotExist) {
		t.Fatal("unlimited store created a quota lock", err)
	}
}
