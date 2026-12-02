// Package artifacts is the sole business-artifact writer. Caller supplied paths
// never become filesystem paths; object names are SHA-256 content addresses.
package artifacts

import (
	"bytes"
	"errors"
	"fmt"
	"io"
	"io/fs"
	"os"
	"path/filepath"
	"regexp"

	"finrun/internal/snapshot"
)

var (
	ErrConflict   = errors.New("immutable artifact conflict")
	ErrCorrupt    = errors.New("artifact content is corrupt")
	digestPattern = regexp.MustCompile(`^[0-9a-f]{64}$`)
	idPattern     = regexp.MustCompile(`^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$`)
)

type Ref struct {
	SHA256 string `json:"sha256"`
	Size   int    `json:"size_bytes"`
}

// Store is the sole business-artifact writer. quota <= 0 means unlimited
// (test/embedding use); a positive quota enables the same reserve-then-write
// admission the HistoryStore uses, so no store can silently fill the disk.
type Store struct {
	root  string
	quota int64
}

func New(root string) (*Store, error) { return newStore(root, 0) }

// NewWithQuota returns a store whose writes are admitted under a byte quota
// serialized by a .quota.lock next to the store root.
func NewWithQuota(root string, quota int64) (*Store, error) {
	if quota <= 0 {
		return nil, errors.New("artifact quota must be positive")
	}
	return newStore(root, quota)
}
func newStore(root string, quota int64) (*Store, error) {
	abs, err := filepath.Abs(root)
	if err != nil {
		return nil, err
	}
	if err = secureDir(abs); err != nil {
		return nil, err
	}
	return &Store{root: abs, quota: quota}, nil
}
func (s *Store) Quota() int64 { return s.quota }

func secureDir(path string) error {
	parent := filepath.Dir(path)
	if parent != path {
		if err := secureDir(parent); err != nil {
			return err
		}
	}
	info, err := os.Lstat(path)
	if errors.Is(err, os.ErrNotExist) {
		if mkdirErr := os.Mkdir(path, 0700); mkdirErr != nil && !errors.Is(mkdirErr, os.ErrExist) {
			return mkdirErr
		}
		info, err = os.Lstat(path)
	}
	if err != nil {
		return err
	}
	if !info.IsDir() || info.Mode()&os.ModeSymlink != 0 {
		return errors.New("artifact directory must not be a symlink")
	}
	return nil
}

func (s *Store) objectPath(digest string) (string, error) {
	if !digestPattern.MatchString(digest) {
		return "", errors.New("invalid artifact digest")
	}
	return filepath.Join(s.root, "objects", digest[:2], digest), nil
}

func (s *Store) Put(raw []byte) (Ref, error) {
	if len(raw) > snapshot.MaxEnvelopeBytes {
		return Ref{}, errors.New("artifact exceeds size limit")
	}
	digest := snapshot.Digest(raw)
	target, _ := s.objectPath(digest)
	if s.quota > 0 {
		f, err := s.quotaLock()
		if err != nil {
			return Ref{}, err
		}
		defer releaseQuota(f)
		if err = s.reserveQuota(map[string][]byte{target: raw}); err != nil {
			return Ref{}, err
		}
	}
	return s.putAdmitted(target, digest, raw)
}

// putAdmitted writes without further quota checks; the caller either holds
// the quota lock or runs an unlimited store.
func (s *Store) putAdmitted(target, digest string, raw []byte) (Ref, error) {
	if err := publishObject(target, raw); err != nil {
		return Ref{}, err
	}
	return Ref{digest, len(raw)}, nil
}

func (s *Store) quotaLock() (*os.File, error) {
	if err := secureDir(s.root); err != nil {
		return nil, err
	}
	path := filepath.Join(s.root, ".quota.lock")
	if info, err := os.Lstat(path); err == nil {
		if !info.Mode().IsRegular() || info.Mode()&os.ModeSymlink != 0 {
			return nil, ErrCorrupt
		}
	} else if !errors.Is(err, os.ErrNotExist) {
		return nil, err
	}
	f, err := os.OpenFile(path, os.O_CREATE|os.O_RDWR, 0600)
	if err != nil {
		return nil, err
	}
	if err = lockQuotaFile(f); err != nil {
		f.Close()
		return nil, err
	}
	opened, e := f.Stat()
	current, e2 := os.Lstat(path)
	if e != nil || e2 != nil || !os.SameFile(opened, current) || !current.Mode().IsRegular() {
		unlockQuotaFile(f)
		f.Close()
		return nil, ErrCorrupt
	}
	return f, nil
}
func releaseQuota(f *os.File) { _ = unlockQuotaFile(f); _ = f.Close() }

func (s *Store) usedBytes() (int64, error) {
	var total int64
	err := filepath.WalkDir(s.root, func(path string, entry fs.DirEntry, err error) error {
		if err != nil {
			return err
		}
		if entry.Type()&os.ModeSymlink != 0 {
			return ErrCorrupt
		}
		// The nested history store owns its own quota; never double-count its
		// subtree in the main store.
		if entry.IsDir() {
			if path == filepath.Join(s.root, "history") {
				return fs.SkipDir
			}
			return nil
		}
		info, e := entry.Info()
		if e != nil {
			return e
		}
		if !info.Mode().IsRegular() {
			return ErrCorrupt
		}
		if path != filepath.Join(s.root, ".quota.lock") {
			total += info.Size()
		}
		return nil
	})
	return total, err
}

// Usage reports admitted bytes under the quota lock.
func (s *Store) Usage() (int64, error) {
	f, err := s.quotaLock()
	if err != nil {
		return 0, err
	}
	defer releaseQuota(f)
	return s.usedBytes()
}

// reserveQuota verifies existing immutable objects before any new files are
// written. It reserves the peak temporary bytes as well as new final object
// bytes.
func (s *Store) reserveQuota(writes map[string][]byte) error {
	used, err := s.usedBytes()
	if err != nil {
		return err
	}
	var additional int64
	for path, raw := range writes {
		if current, e := readChecked(path, snapshot.MaxEnvelopeBytes); e == nil {
			if !bytes.Equal(current, raw) {
				return ErrConflict
			}
			continue
		} else if !errors.Is(e, os.ErrNotExist) {
			return e
		}
		additional += int64(len(raw))
	}
	if additional > s.quota-used {
		return ErrQuota
	}
	return nil
}

func readChecked(path string, max int) ([]byte, error) {
	info, err := os.Lstat(path)
	if err != nil {
		return nil, err
	}
	if !info.Mode().IsRegular() || info.Mode()&os.ModeSymlink != 0 || info.Size() > int64(max) {
		return nil, ErrCorrupt
	}
	f, err := os.Open(path)
	if err != nil {
		return nil, err
	}
	defer f.Close()
	opened, err := f.Stat()
	if err != nil {
		return nil, err
	}
	if !os.SameFile(info, opened) {
		return nil, ErrCorrupt
	}
	raw, err := io.ReadAll(io.LimitReader(f, int64(max)+1))
	if err != nil {
		return nil, err
	}
	if len(raw) > max {
		return nil, ErrCorrupt
	}
	// Return logical (uncompressed) bytes; digest and size checks above max
	// apply to the logical content either way.
	return decompressObject(raw, max)
}

func (s *Store) Get(ref Ref) ([]byte, error) {
	path, err := s.objectPath(ref.SHA256)
	if err != nil {
		return nil, err
	}
	if ref.Size < 0 || ref.Size > snapshot.MaxEnvelopeBytes {
		return nil, ErrCorrupt
	}
	// Recheck components on reads as well as writes.
	if err = secureDir(filepath.Dir(path)); err != nil {
		return nil, err
	}
	raw, err := readChecked(path, snapshot.MaxEnvelopeBytes)
	if err != nil {
		return nil, err
	}
	if len(raw) != ref.Size || snapshot.Digest(raw) != ref.SHA256 {
		return nil, ErrCorrupt
	}
	return raw, nil
}

// publish installs exclusively a synced temporary file into its final name.
// logical is the content identity used for the immutability check; disk is
// what lands on the filesystem (compressed for object targets).
func publishEncoded(target string, logical, disk []byte) error {
	if err := secureDir(filepath.Dir(target)); err != nil {
		return err
	}
	if current, err := readChecked(target, snapshot.MaxEnvelopeBytes); err == nil {
		if !bytes.Equal(current, logical) {
			return ErrConflict
		}
		return nil
	} else if !errors.Is(err, os.ErrNotExist) {
		return err
	}
	f, err := os.CreateTemp(filepath.Dir(target), ".pending-")
	if err != nil {
		return err
	}
	tmp := f.Name()
	defer os.Remove(tmp)
	if _, err = f.Write(disk); err != nil {
		f.Close()
		return err
	}
	if err = f.Sync(); err != nil {
		f.Close()
		return err
	}
	if err = f.Close(); err != nil {
		return err
	}
	if err = installExclusive(tmp, target); err != nil {
		if !errors.Is(err, os.ErrExist) {
			return fmt.Errorf("exclusive artifact publish: %w", err)
		}
		current, readErr := readChecked(target, snapshot.MaxEnvelopeBytes)
		if readErr != nil {
			return readErr
		}
		if !bytes.Equal(current, logical) {
			return ErrConflict
		}
	}
	// Sync the directory where supported. A Windows directory cannot be opened
	// for Sync; file FlushFileBuffers above still completed before publish.
	if dir, openErr := os.Open(filepath.Dir(target)); openErr == nil {
		_ = dir.Sync()
		_ = dir.Close()
	}
	return nil
}

// publish writes the logical bytes verbatim (receipts and other plain files).
func publish(target string, raw []byte) error { return publishEncoded(target, raw, raw) }

// publishObject installs the logical bytes; compression is an on-disk detail
// invisible to digests, receipts and quota reservation.
func publishObject(target string, raw []byte) error {
	return publishEncoded(target, raw, compressObject(raw))
}

// Receipt freezes one owner/run's exact manifest. Identifiers are hashed into
// path segments, avoiding Windows reserved names and cross-owner traversal.
func (s *Store) Receipt(owner, run string, raw []byte) (Ref, error) {
	if !idPattern.MatchString(owner) || !idPattern.MatchString(run) {
		return Ref{}, errors.New("invalid owner/run")
	}
	if len(raw) > snapshot.MaxEnvelopeBytes {
		return Ref{}, errors.New("receipt exceeds size limit")
	}
	path := filepath.Join(s.root, "receipts", snapshot.Digest([]byte(owner)), snapshot.Digest([]byte(run))+".json")
	digest := snapshot.Digest(raw)
	objectPath, err := s.objectPath(digest)
	if err != nil {
		return Ref{}, err
	}
	if s.quota > 0 {
		f, lockErr := s.quotaLock()
		if lockErr != nil {
			return Ref{}, lockErr
		}
		defer releaseQuota(f)
		if lockErr = s.reserveQuota(map[string][]byte{path: raw, objectPath: raw}); lockErr != nil {
			return Ref{}, lockErr
		}
		if lockErr = publish(path, raw); lockErr != nil {
			return Ref{}, lockErr
		}
		return s.putAdmitted(objectPath, digest, raw)
	}
	if err = publish(path, raw); err != nil {
		return Ref{}, err
	}
	return s.putAdmitted(objectPath, digest, raw)
}
