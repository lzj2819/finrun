package artifacts

import (
	"encoding/json"
	"errors"
	"io/fs"
	"os"
	"path/filepath"
	"strings"
	"time"

	"finrun/internal/snapshot"
)

// GCReport records one garbage-collection pass. Orphan objects are immutable
// content bytes that no receipt references; pending files are crash leftovers
// of publish() that never reached an exclusive rename.
type GCReport struct {
	Receipts         int   `json:"receipts"`
	ReachableObjects int   `json:"reachable_objects"`
	OrphanObjects    int   `json:"orphan_objects"`
	OrphanBytes      int64 `json:"orphan_bytes"`
	ReclaimedBytes   int64 `json:"orphan_bytes_reclaimed"`
	PendingDeleted   int   `json:"pending_files_deleted"`
	DurationMS       int64 `json:"duration_ms"`
	DryRun           bool  `json:"dry_run"`
}

// pendingMinAge bounds how long a crashed .pending-* temporary may survive.
// Successful publishes rename their temporary immediately, so anything older
// is definitively garbage.
const pendingMinAge = 24 * time.Hour

const maxReceiptChainDepth = 64

func (s *HistoryStore) Quota() int64 { return s.quota }

// CollectGarbage removes unreferenced objects while holding the quota lock.
// The same lock serializes every freeze, so once it is held the receipt graph
// is final and any unlisted object is a definitive orphan of an interrupted
// freeze. minAge adds a conservative grace window on top. An unparseable
// receipt, a foreign file name inside objects/, or a store with objects but
// zero receipts aborts the pass instead of risking live data.
func (s *HistoryStore) CollectGarbage(minAge time.Duration, dryRun bool, registeredObjects ...string) (GCReport, error) {
	started := time.Now()
	report := GCReport{DryRun: dryRun}
	if minAge < 0 {
		return report, errors.New("negative gc grace period")
	}
	f, err := s.lock()
	if err != nil {
		return report, err
	}
	defer releaseQuota(f)
	reachable := map[string]bool{}
	for _, digest := range registeredObjects {
		if !digestPattern.MatchString(digest) {
			return report, errors.New("invalid recorded history artifact")
		}
		reachable[digest] = true
	}
	err = filepath.WalkDir(filepath.Join(s.store.root, "receipts"), func(path string, entry fs.DirEntry, err error) error {
		if err != nil {
			return err
		}
		if entry.IsDir() {
			return nil
		}
		if entry.Type()&os.ModeSymlink != 0 {
			return ErrCorrupt
		}
		raw, e := readChecked(path, snapshot.MaxEnvelopeBytes)
		if e != nil {
			return e
		}
		report.Receipts++
		return s.collectReceiptRefs(raw, reachable, 0)
	})
	if err != nil && !errors.Is(err, os.ErrNotExist) {
		return report, err
	}
	if report.Receipts == 0 {
		if objects, e := s.countObjects(); e != nil {
			return report, e
		} else if objects > 0 {
			return report, errors.New("refusing to collect a store with objects but no receipts")
		}
	}
	cutoff := time.Now().Add(-minAge)
	pendingCutoff := time.Now().Add(-pendingMinAge)
	err = filepath.WalkDir(s.store.root, func(path string, entry fs.DirEntry, err error) error {
		if err != nil {
			return err
		}
		if entry.Type()&os.ModeSymlink != 0 {
			return ErrCorrupt
		}
		if entry.IsDir() {
			return nil
		}
		info, e := entry.Info()
		if e != nil {
			return e
		}
		if !info.Mode().IsRegular() {
			return ErrCorrupt
		}
		if strings.HasPrefix(entry.Name(), ".pending-") {
			if info.ModTime().After(pendingCutoff) {
				return nil
			}
			report.PendingDeleted++
			if !dryRun {
				return os.Remove(path)
			}
			return nil
		}
		if path == filepath.Join(s.store.root, ".quota.lock") || !isObjectsPath(s.store.root, path) {
			return nil
		}
		name := entry.Name()
		if !digestPattern.MatchString(name) {
			return ErrCorrupt
		}
		if reachable[name] {
			report.ReachableObjects++
			return nil
		}
		if info.ModTime().After(cutoff) {
			return nil
		}
		report.OrphanObjects++
		report.OrphanBytes += info.Size()
		if !dryRun {
			if e = os.Remove(path); e != nil {
				return e
			}
			report.ReclaimedBytes += info.Size()
		}
		return nil
	})
	report.DurationMS = time.Since(started).Milliseconds()
	return report, err
}

func isObjectsPath(root, path string) bool {
	parent := filepath.Dir(path)
	return parent != root && filepath.Base(filepath.Dir(parent)) == "objects"
}

func (s *HistoryStore) countObjects() (int, error) {
	count := 0
	err := filepath.WalkDir(filepath.Join(s.store.root, "objects"), func(path string, entry fs.DirEntry, err error) error {
		if err != nil {
			return err
		}
		if !entry.IsDir() {
			count++
		}
		return nil
	})
	if errors.Is(err, os.ErrNotExist) {
		return 0, nil
	}
	return count, err
}

// collectReceiptRefs marks every object a frozen receipt keeps alive. The
// receipt bytes themselves are also stored as a regular object, so their
// digest is reachable too. A parent receipt is followed recursively: its
// object holds the identical receipt JSON, which keeps a manually deleted
// receipts/ copy from orphaning the whole ancestry.
func (s *HistoryStore) collectReceiptRefs(raw []byte, reachable map[string]bool, depth int) error {
	if depth > maxReceiptChainDepth {
		return errors.New("history receipt parent chain too deep")
	}
	var frozen FrozenHistory
	if json.Unmarshal(raw, &frozen) != nil || frozen.SchemaVersion != "history-freeze.1.0" {
		return errors.New("history receipt is not parseable")
	}
	mark := func(refs ...Ref) error {
		for _, r := range refs {
			if r.SHA256 == "" {
				continue
			}
			if !digestPattern.MatchString(r.SHA256) || r.Size < 0 {
				return errors.New("history receipt references an invalid object")
			}
			reachable[r.SHA256] = true
		}
		return nil
	}
	reachable[snapshot.Digest(raw)] = true
	if err := mark(frozen.Dataset, frozen.Envelope); err != nil {
		return err
	}
	refs := make([]Ref, 0, len(frozen.RawResponses)+4)
	for _, r := range frozen.RawResponses {
		refs = append(refs, r)
	}
	if frozen.AnalysisEnvelope != nil {
		refs = append(refs, *frozen.AnalysisEnvelope)
	}
	if frozen.AnalysisMetadata != nil {
		refs = append(refs, *frozen.AnalysisMetadata)
	}
	if frozen.SourceOperation != nil {
		refs = append(refs, frozen.SourceOperation.Evidence)
	}
	if err := mark(refs...); err != nil {
		return err
	}
	if frozen.ParentReceipt == nil || reachable[frozen.ParentReceipt.SHA256] {
		return nil
	}
	reachable[frozen.ParentReceipt.SHA256] = true
	path, err := s.store.objectPath(frozen.ParentReceipt.SHA256)
	if err != nil {
		return err
	}
	parentRaw, err := readChecked(path, snapshot.MaxEnvelopeBytes)
	if errors.Is(err, os.ErrNotExist) {
		// The receipts/ walk covers the parent copy; a fully missing parent
		// already lost its ancestry and GC must not treat that as corruption.
		return nil
	}
	return s.collectReceiptRefs(parentRaw, reachable, depth+1)
}
