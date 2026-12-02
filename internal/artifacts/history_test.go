package artifacts

import (
	"encoding/json"
	"errors"
	"os"
	"path/filepath"
	"sync"
	"sync/atomic"
	"testing"

	"finrun/internal/snapshot"
)

func historyFixture(t *testing.T) []byte {
	t.Helper()
	raw, e := os.ReadFile(filepath.Join("..", "..", "contracts", "fixtures", "history-cn-controlled.json"))
	if e != nil {
		t.Fatal(e)
	}
	return raw
}
func TestHistoryFreezeReceiptConflictAndRestart(t *testing.T) {
	root := t.TempDir()
	store, err := NewHistoryStore(root)
	if err != nil {
		t.Fatal(err)
	}
	raw := historyFixture(t)
	frozen, err := store.FreezeHistory("owner-a", "run-a", raw)
	if err != nil {
		t.Fatal(err)
	}
	used, _ := store.Usage()
	again, err := store.FreezeHistory("owner-a", "run-a", raw)
	usedAgain, _ := store.Usage()
	if err != nil || again.Receipt != frozen.Receipt || usedAgain != used {
		t.Fatal("repeat freeze was not immutable/deduplicated", err)
	}
	obj, _ := snapshot.DecodeObject(raw)
	obj["request_count"] = 4
	changed, _ := json.Marshal(obj)
	if _, err = store.FreezeHistory("owner-a", "run-a", changed); !errors.Is(err, ErrConflict) {
		t.Fatal("replaced receipt", err)
	}
	usedAgain, _ = store.Usage()
	if usedAgain != used {
		t.Fatal("conflicting receipt leaked new objects")
	}
	reopened, err := NewHistoryStore(root)
	if err != nil {
		t.Fatal(err)
	}
	if body, err := reopened.Get(frozen.Envelope); err != nil || snapshot.Digest(body) != frozen.Envelope.SHA256 {
		t.Fatal("restart changed frozen data", err)
	}
	other, err := reopened.FreezeHistory("owner-b", "run-a", raw)
	if err != nil || other.Receipt == frozen.Receipt {
		t.Fatal("owner receipts not isolated", err)
	}
}
func TestHistoryQuotaRejectsWholeFreezeBeforePublication(t *testing.T) {
	store, err := newHistoryStore(t.TempDir(), 100)
	if err != nil {
		t.Fatal(err)
	}
	if _, err = store.FreezeHistory("owner-a", "run-a", historyFixture(t)); !errors.Is(err, ErrQuota) {
		t.Fatal(err)
	}
	if used, _ := store.Usage(); used != 0 {
		t.Fatal("quota rejection left partial freeze", used)
	}
}
func TestHistoryQuotaCountsCrashFilesAndRetainsReadableObjects(t *testing.T) {
	root := t.TempDir()
	s, err := newHistoryStore(root, 16)
	if err != nil {
		t.Fatal(err)
	}
	ref, err := s.Put([]byte("12345678"))
	if err != nil {
		t.Fatal(err)
	}
	if err = os.WriteFile(filepath.Join(root, "history", ".pending-crash"), []byte("orphan!!"), 0600); err != nil {
		t.Fatal(err)
	}
	restart, _ := newHistoryStore(root, 16)
	if _, err = restart.Put([]byte("new")); !errors.Is(err, ErrQuota) {
		t.Fatal("crash files not charged", err)
	}
	if _, err = restart.Get(ref); err != nil {
		t.Fatal("quota blocked existing read", err)
	}
	if _, err = restart.Put([]byte("12345678")); err != nil {
		t.Fatal("existing identical object charged again", err)
	}
}
func TestHistoryQuotaSerializesIndependentStores(t *testing.T) {
	root := t.TempDir()
	a, _ := newHistoryStore(root, 16)
	b, _ := newHistoryStore(root, 16)
	var wg sync.WaitGroup
	var admitted atomic.Int32
	for i := 0; i < 16; i++ {
		wg.Add(1)
		go func(i int) {
			defer wg.Done()
			s := a
			if i%2 == 0 {
				s = b
			}
			_, e := s.Put([]byte{byte(i), 1, 2, 3, 4, 5, 6, 7})
			if e == nil {
				admitted.Add(1)
			} else if !errors.Is(e, ErrQuota) {
				t.Error(e)
			}
		}(i)
	}
	wg.Wait()
	used, err := a.Usage()
	if err != nil || used != 16 || admitted.Load() != 2 {
		t.Fatal("concurrent quota oversubscribed", used, admitted.Load(), err)
	}
}
