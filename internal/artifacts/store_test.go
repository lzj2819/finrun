package artifacts

import (
	"errors"
	"os"
	"path/filepath"
	"sync"
	"testing"
)

func TestConcurrentImmutableObjectsAndReceipt(t *testing.T) {
	s, err := New(t.TempDir())
	if err != nil {
		t.Fatal(err)
	}
	var wg sync.WaitGroup
	for i := 0; i < 12; i++ {
		wg.Add(1)
		go func() {
			defer wg.Done()
			ref, err := s.Put([]byte("same source"))
			if err != nil {
				t.Error(err)
				return
			}
			if _, err = s.Get(ref); err != nil {
				t.Error(err)
			}
		}()
	}
	wg.Wait()
	if _, err = s.Receipt("alice", "run:1", []byte("first")); err != nil {
		t.Fatal(err)
	}
	if _, err = s.Receipt("alice", "run:1", []byte("first")); err != nil {
		t.Fatal(err)
	}
	if _, err = s.Receipt("alice", "run:1", []byte("second")); !errors.Is(err, ErrConflict) {
		t.Fatalf("must not overwrite receipt: %v", err)
	}
	if _, err = s.Receipt("bob", "run:1", []byte("second")); err != nil {
		t.Fatal(err)
	}
}

func TestRejectCorruptObjectsAndInvalidIdentity(t *testing.T) {
	s, initErr := New(t.TempDir())
	if initErr != nil {
		t.Fatal(initErr)
	}
	ref, err := s.Put([]byte("value"))
	if err != nil {
		t.Fatal(err)
	}
	path, _ := s.objectPath(ref.SHA256)
	if err = os.WriteFile(path, []byte("other"), 0600); err != nil {
		t.Fatal(err)
	}
	if _, err = s.Get(ref); !errors.Is(err, ErrCorrupt) {
		t.Fatalf("corrupt object accepted %v", err)
	}
	if _, err = s.Put([]byte("value")); !errors.Is(err, ErrConflict) {
		t.Fatalf("corrupt existing object overwritten %v", err)
	}
	for _, id := range []string{"../escape", "", "a/b"} {
		if _, err = s.Receipt(id, "run", nil); err == nil {
			t.Fatal("invalid id accepted")
		}
	}
	if _, err = s.Get(Ref{"../escape", 0}); err == nil {
		t.Fatal("invalid digest accepted")
	}
}

func TestNoPendingFilesAfterPublish(t *testing.T) {
	s, initErr := New(t.TempDir())
	if initErr != nil {
		t.Fatal(initErr)
	}
	ref, err := s.Put([]byte("bounded"))
	if err != nil {
		t.Fatal(err)
	}
	path, _ := s.objectPath(ref.SHA256)
	names, err := filepath.Glob(filepath.Join(filepath.Dir(path), ".pending-*"))
	if err != nil || len(names) != 0 {
		t.Fatalf("temporary files leaked %v %v", names, err)
	}
}
