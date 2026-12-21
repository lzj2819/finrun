package artifacts

import (
	"errors"
	"os"
	"path/filepath"
	"testing"
	"time"

	"finrun/internal/snapshot"
)

func touchAge(t *testing.T, path string, age time.Duration) {
	t.Helper()
	when := time.Now().Add(-age)
	if e := os.Chtimes(path, when, when); e != nil {
		t.Fatal(e)
	}
}

func TestGCRetainsReachableObjectsAndReportsOrphans(t *testing.T) {
	store, err := newHistoryStore(t.TempDir(), HistoryQuotaBytes)
	if err != nil {
		t.Fatal(err)
	}
	frozen, err := store.FreezeHistory("owner-a", "run-a", historyFixture(t))
	if err != nil {
		t.Fatal(err)
	}
	orphan := filepath.Join(store.store.root, "objects", "ab", snapshot.Digest([]byte("orphan-bytes")))
	if err = os.MkdirAll(filepath.Dir(orphan), 0700); err != nil {
		t.Fatal(err)
	}
	if err = os.WriteFile(orphan, []byte("orphan-bytes"), 0600); err != nil {
		t.Fatal(err)
	}
	report, err := store.CollectGarbage(0, true)
	if err != nil {
		t.Fatal(err)
	}
	if report.DryRun != true || report.OrphanObjects != 1 || report.OrphanBytes != int64(len("orphan-bytes")) || report.ReclaimedBytes != 0 {
		t.Fatal("dry run misreported", report)
	}
	if _, err = os.Lstat(orphan); err != nil {
		t.Fatal("dry run deleted an object", err)
	}
	if _, err = store.Get(frozen.Envelope); err != nil {
		t.Fatal("dry run lost frozen data", err)
	}
	report, err = store.CollectGarbage(0, false)
	if err != nil {
		t.Fatal(err)
	}
	if report.ReclaimedBytes != int64(len("orphan-bytes")) || report.ReachableObjects == 0 || report.Receipts != 1 {
		t.Fatal("gc report incomplete", report)
	}
	if _, err = os.Lstat(orphan); !errors.Is(err, os.ErrNotExist) {
		t.Fatal("orphan survived collection", err)
	}
	if _, err = store.Get(frozen.Envelope); err != nil {
		t.Fatal("gc deleted a reachable object", err)
	}
}

func TestGCHonorsGracePeriodAndPendingAge(t *testing.T) {
	store, err := newHistoryStore(t.TempDir(), HistoryQuotaBytes)
	if err != nil {
		t.Fatal(err)
	}
	if _, err = store.FreezeHistory("owner-a", "run-a", historyFixture(t)); err != nil {
		t.Fatal(err)
	}
	orphan := filepath.Join(store.store.root, "objects", "ab", snapshot.Digest([]byte("young-orphan")))
	if err = os.MkdirAll(filepath.Dir(orphan), 0700); err != nil {
		t.Fatal(err)
	}
	if err = os.WriteFile(orphan, []byte("young-orphan"), 0600); err != nil {
		t.Fatal(err)
	}
	freshPending := filepath.Join(store.store.root, ".pending-fresh")
	stalePending := filepath.Join(store.store.root, ".pending-stale")
	if err = os.WriteFile(freshPending, []byte("x"), 0600); err != nil {
		t.Fatal(err)
	}
	if err = os.WriteFile(stalePending, []byte("x"), 0600); err != nil {
		t.Fatal(err)
	}
	touchAge(t, stalePending, 48*time.Hour)
	report, err := store.CollectGarbage(time.Hour, false)
	if err != nil {
		t.Fatal(err)
	}
	if report.OrphanObjects != 0 {
		t.Fatal("grace window ignored", report)
	}
	if report.PendingDeleted != 1 {
		t.Fatal("pending age window ignored", report)
	}
	if _, err = os.Lstat(freshPending); err != nil {
		t.Fatal("fresh pending deleted", err)
	}
	if _, err = os.Lstat(stalePending); !errors.Is(err, os.ErrNotExist) {
		t.Fatal("stale pending survived", err)
	}
	report, err = store.CollectGarbage(0, false)
	if err != nil {
		t.Fatal(err)
	}
	if report.OrphanObjects != 1 {
		t.Fatal("expired orphan not collected", report)
	}
}

func TestGCFollowsParentReceiptAncestry(t *testing.T) {
	store, err := newHistoryStore(t.TempDir(), HistoryQuotaBytes)
	if err != nil {
		t.Fatal(err)
	}
	parent, err := store.FreezeHistory("owner-a", "run-parent", historyFixture(t))
	if err != nil {
		t.Fatal(err)
	}
	child, err := store.FreezeInherited("owner-a", "run-child", parent.Receipt)
	if err != nil {
		t.Fatal(err)
	}
	// Simulate losing the parent receipts/ copy: ancestry must survive through
	// the child's ParentReceipt reference alone.
	parentReceiptPath := filepath.Join(store.store.root, "receipts", snapshot.Digest([]byte("owner-a")), snapshot.Digest([]byte("run-parent"))+".json")
	if err = os.Remove(parentReceiptPath); err != nil {
		t.Fatal(err)
	}
	if _, err = store.CollectGarbage(0, false); err != nil {
		t.Fatal(err)
	}
	if _, err = store.Get(parent.Envelope); err != nil {
		t.Fatal("gc severed the parent ancestry", err)
	}
	if _, err = store.Get(child.Envelope); err != nil {
		t.Fatal("gc severed the child ancestry", err)
	}
}

func TestGCRefusesObjectsWithoutReceiptsAndFailsClosed(t *testing.T) {
	store, err := newHistoryStore(t.TempDir(), HistoryQuotaBytes)
	if err != nil {
		t.Fatal(err)
	}
	orphan := filepath.Join(store.store.root, "objects", "ab", snapshot.Digest([]byte("no-receipts")))
	if err = os.MkdirAll(filepath.Dir(orphan), 0700); err != nil {
		t.Fatal(err)
	}
	if err = os.WriteFile(orphan, []byte("no-receipts"), 0600); err != nil {
		t.Fatal(err)
	}
	if _, err = store.CollectGarbage(0, false); err == nil || err.Error() != "refusing to collect a store with objects but no receipts" {
		t.Fatal("unrefused empty-receipt store", err)
	}
	if _, err = os.Lstat(orphan); err != nil {
		t.Fatal("refused pass still deleted", err)
	}
	if _, err = store.FreezeHistory("owner-a", "run-a", historyFixture(t)); err != nil {
		t.Fatal(err)
	}
	receiptPath := filepath.Join(store.store.root, "receipts", snapshot.Digest([]byte("owner-a")), snapshot.Digest([]byte("run-a"))+".json")
	if err = os.WriteFile(receiptPath, []byte("{not-json"), 0600); err != nil {
		t.Fatal(err)
	}
	if _, err = store.CollectGarbage(0, false); err == nil {
		t.Fatal("corrupt receipt accepted")
	}
}

func TestGCFreesQuotaForNewFreezes(t *testing.T) {
	root := t.TempDir()
	store, err := newHistoryStore(root, HistoryQuotaBytes)
	if err != nil {
		t.Fatal(err)
	}
	if _, err = store.FreezeHistory("owner-a", "run-a", historyFixture(t)); err != nil {
		t.Fatal(err)
	}
	used, err := store.Usage()
	if err != nil {
		t.Fatal(err)
	}
	tight, err := newHistoryStore(root, used+8)
	if err != nil {
		t.Fatal(err)
	}
	crash := filepath.Join(tight.store.root, "objects", "ab", snapshot.Digest([]byte("crash-leftover-16")))
	if err = os.MkdirAll(filepath.Dir(crash), 0700); err != nil {
		t.Fatal(err)
	}
	if err = os.WriteFile(crash, []byte("crash-leftover-16"), 0600); err != nil {
		t.Fatal(err)
	}
	if _, err = tight.Put([]byte("12345678")); !errors.Is(err, ErrQuota) {
		t.Fatal(err)
	}
	if _, err = tight.CollectGarbage(0, false); err != nil {
		t.Fatal(err)
	}
	if _, err = tight.Put([]byte("12345678")); err != nil {
		t.Fatal("gc did not refund orphaned quota", err)
	}
}

func TestGCProtectsRegisteredAndRecentlyReusedObjects(t *testing.T) {
	store, err := newHistoryStore(t.TempDir(), HistoryQuotaBytes)
	if err != nil {
		t.Fatal(err)
	}
	if _, err = store.FreezeHistory("owner-a", "run-a", historyFixture(t)); err != nil {
		t.Fatal(err)
	}
	old := func(raw string) Ref {
		t.Helper()
		ref, err := store.Put([]byte(raw))
		if err != nil {
			t.Fatal(err)
		}
		path, err := store.store.objectPath(ref.SHA256)
		if err != nil {
			t.Fatal(err)
		}
		touchAge(t, path, 48*time.Hour)
		return ref
	}
	registered := old("database artifact")
	reused := old("admission completed after roots were read")
	unregistered := old("true orphan")
	if ref, err := store.Put([]byte("admission completed after roots were read")); err != nil || ref != reused {
		t.Fatal(ref, err)
	}
	out, err := store.CollectGarbage(24*time.Hour, false, registered.SHA256)
	if err != nil || out.OrphanObjects != 1 {
		t.Fatalf("GC: %+v, %v", out, err)
	}
	for _, ref := range []Ref{registered, reused} {
		if _, err := store.Get(ref); err != nil {
			t.Fatal("referenced or newly reused object lost", err)
		}
	}
	if _, err := store.Get(unregistered); !errors.Is(err, os.ErrNotExist) {
		t.Fatal("unregistered orphan survived", err)
	}
}
