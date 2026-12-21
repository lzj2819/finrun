package artifacts

import (
	"bytes"
	"encoding/json"
	"errors"
	"os"
	"path/filepath"
	"sort"
	"time"

	"finrun/internal/history"
	"finrun/internal/snapshot"
)

const HistoryQuotaBytes int64 = 3 << 30

func (s *Store) History() (*HistoryStore, error) { return NewHistoryStore(s.root) }

var ErrQuota = errors.New("history artifact quota exhausted; retained versions were not deleted")

// HistoryStore has a separate namespace and quota. OS file locking serializes
// reservations across processes and releases the lock on process death. Pending
// and orphan files count on every scan, so restart cannot refund used storage.
type HistoryStore struct {
	store *Store
	quota int64
}

func NewHistoryStore(artifactRoot string) (*HistoryStore, error) {
	return newHistoryStore(artifactRoot, HistoryQuotaBytes)
}
func newHistoryStore(root string, quota int64) (*HistoryStore, error) {
	if quota <= 0 {
		return nil, errors.New("history quota must be positive")
	}
	s, err := newStore(filepath.Join(root, "history"), quota)
	if err != nil {
		return nil, err
	}
	return &HistoryStore{store: s, quota: quota}, nil
}

// The quota machinery lives on Store and is shared with the main store; the
// history lock file sits inside this store's own root, so the two stores
// never contend.
func (s *HistoryStore) lock() (*os.File, error)                { return s.store.quotaLock() }
func (s *HistoryStore) used() (int64, error)                   { return s.store.usedBytes() }
func (s *HistoryStore) reserve(writes map[string][]byte) error { return s.store.reserveQuota(writes) }

func (s *HistoryStore) Usage() (int64, error) { return s.store.Usage() }

func (s *HistoryStore) Get(ref Ref) ([]byte, error) { return s.store.Get(ref) }
func (s *HistoryStore) Put(raw []byte) (Ref, error) {
	if len(raw) > snapshot.MaxEnvelopeBytes {
		return Ref{}, errors.New("history object exceeds limit")
	}
	digest := snapshot.Digest(raw)
	path, _ := s.store.objectPath(digest)
	f, err := s.lock()
	if err != nil {
		return Ref{}, err
	}
	defer releaseQuota(f)
	if err = s.reserve(map[string][]byte{path: raw}); err != nil {
		return Ref{}, err
	}
	// The main-store Put would re-lock its own quota; write admitted directly.
	ref, err := s.store.putAdmitted(path, digest, raw)
	if err != nil {
		return Ref{}, err
	}
	// A reused orphan can be promoted to a registered artifact immediately
	// after this Put. Renew the GC grace while still holding the quota lock.
	now := time.Now()
	if err = os.Chtimes(path, now, now); err != nil {
		return Ref{}, err
	}
	return ref, nil
}

type FrozenHistory struct {
	ParentReceipt     *Ref              `json:"parent_receipt,omitempty"`
	AnalysisInputHash string            `json:"analysis_input_hash,omitempty"`
	AnalysisEnvelope  *Ref              `json:"analysis_envelope,omitempty"`
	AnalysisMetadata  *Ref              `json:"analysis_metadata,omitempty"`
	SchemaVersion     string            `json:"schema_version"`
	OwnerID           string            `json:"owner_id"`
	RunID             string            `json:"run_id"`
	Company           history.Security  `json:"company"`
	InputHash         string            `json:"input_hash"`
	EffectiveHash     string            `json:"effective_hash"`
	ObservedAt        string            `json:"observed_at"`
	MappingVersion    string            `json:"mapping_version"`
	DatasetVersion    string            `json:"dataset_version"`
	Dataset           Ref               `json:"dataset"`
	Envelope          Ref               `json:"envelope"`
	RawResponses      map[string]Ref    `json:"raw_responses"`
	Receipt           Ref               `json:"-"`
	SourceOperation   *HistoryOperation `json:"source_operation,omitempty"`
}

type HistoryOperation struct {
	Kind          string `json:"kind"`
	InstanceID    string `json:"instance_id"`
	OperationID   string `json:"operation_id"`
	ReceiptSHA256 string `json:"receipt_sha256"`
	ExitConfirmed bool   `json:"exit_confirmed"`
	Evidence      Ref    `json:"evidence"`
}

// FreezeHistoryOperation binds the terminal receipt and original HTTP view to
// the immutable financial input before a caller may ACK the service.
func (s *HistoryStore) FreezeHistoryOperation(owner, run string, operationRaw []byte) (FrozenHistory, error) {
	obj, err := snapshot.DecodeObject(operationRaw)
	if err != nil {
		return FrozenHistory{}, err
	}
	instance, _ := obj["instance_id"].(string)
	operation, _ := obj["operation_id"].(string)
	receipt, _ := obj["receipt_sha256"].(string)
	if obj["schema_version"] != "0.2.0" || obj["kind"] != "history_bundle" || obj["status"] != "completed" || obj["exit_confirmed"] != true || !idPattern.MatchString(instance) || !idPattern.MatchString(operation) || !digestPattern.MatchString(receipt) {
		return FrozenHistory{}, errors.New("history operation is not a verified completed terminal")
	}
	delete(obj, "receipt_sha256")
	actual, err := history.Hash(obj)
	if err != nil || actual != receipt {
		return FrozenHistory{}, errors.New("history operation receipt mismatch")
	}
	raw, err := history.Canonical(obj["result"])
	if err != nil {
		return FrozenHistory{}, err
	}
	return s.freezeHistory(owner, run, raw, &HistoryOperation{Kind: "history_bundle", InstanceID: instance, OperationID: operation, ReceiptSHA256: receipt, ExitConfirmed: true}, operationRaw, nil, nil)
}

func (s *HistoryStore) FreezeHistory(owner, run string, raw []byte) (FrozenHistory, error) {
	return s.freezeHistory(owner, run, raw, nil, nil, nil, nil)
}

// FreezeComposedAnalysis requires an owned parent receipt and, for a new remote
// profile, a verified terminal metadata operation. The original financial
// source receipt stays reachable through ParentReceipt.
func (s *HistoryStore) FreezeComposedAnalysis(owner, run string, analysisRaw []byte, parentRef Ref, operationRaw []byte) (FrozenHistory, error) {
	parentRaw, err := s.Get(parentRef)
	if err != nil {
		return FrozenHistory{}, err
	}
	var parent FrozenHistory
	if json.Unmarshal(parentRaw, &parent) != nil || parent.OwnerID != owner || parent.SchemaVersion != "history-freeze.1.0" {
		return FrozenHistory{}, ErrConflict
	}
	analysis, err := history.ValidateAnalysis(analysisRaw)
	if err != nil || analysis.History.InputHash != parent.InputHash {
		return FrozenHistory{}, ErrConflict
	}
	var operation *HistoryOperation
	if analysis.History.Dataset.Company.Market != "CN" {
		obj, err := snapshot.DecodeObject(operationRaw)
		if err != nil {
			return FrozenHistory{}, err
		}
		receipt, _ := obj["receipt_sha256"].(string)
		instance, _ := obj["instance_id"].(string)
		physical, _ := obj["operation_id"].(string)
		delete(obj, "receipt_sha256")
		actual, _ := history.Hash(obj)
		if obj["schema_version"] != "0.2.0" || obj["kind"] != "history_identity" || obj["status"] != "completed" || obj["exit_confirmed"] != true || !idPattern.MatchString(instance) || !idPattern.MatchString(physical) || !digestPattern.MatchString(receipt) || actual != receipt {
			return FrozenHistory{}, ErrConflict
		}
		resultRaw, _ := history.Canonical(obj["result"])
		composed, err := history.ComposeAnalysis(analysis.History, resultRaw)
		if err != nil || !bytes.Equal(composed, analysisRaw) {
			return FrozenHistory{}, ErrConflict
		}
		operation = &HistoryOperation{Kind: "history_identity", InstanceID: instance, OperationID: physical, ReceiptSHA256: receipt, ExitConfirmed: true}
	}
	historyRaw, err := history.Canonical(analysis.Object["history"])
	if err != nil {
		return FrozenHistory{}, err
	}
	return s.freezeHistory(owner, run, historyRaw, operation, operationRaw, analysisRaw, &parentRef)
}

func (s *HistoryStore) FreezeAnalysisOperation(owner, run string, operationRaw []byte) (FrozenHistory, error) {
	obj, err := snapshot.DecodeObject(operationRaw)
	if err != nil {
		return FrozenHistory{}, err
	}
	instance, _ := obj["instance_id"].(string)
	operation, _ := obj["operation_id"].(string)
	receipt, _ := obj["receipt_sha256"].(string)
	if obj["schema_version"] != "0.2.0" || obj["kind"] != "history_analysis_bundle" || obj["status"] != "completed" || obj["exit_confirmed"] != true || !idPattern.MatchString(instance) || !idPattern.MatchString(operation) || !digestPattern.MatchString(receipt) {
		return FrozenHistory{}, errors.New("analysis operation is not a verified completed terminal")
	}
	delete(obj, "receipt_sha256")
	actual, err := history.Hash(obj)
	if err != nil || actual != receipt {
		return FrozenHistory{}, errors.New("analysis operation receipt mismatch")
	}
	analysisRaw, err := history.Canonical(obj["result"])
	if err != nil {
		return FrozenHistory{}, err
	}
	envelope, err := history.ValidateAnalysis(analysisRaw)
	if err != nil {
		return FrozenHistory{}, err
	}
	return s.freezeHistory(owner, run, envelope.HistoryRaw, &HistoryOperation{Kind: "history_analysis_bundle", InstanceID: instance, OperationID: operation, ReceiptSHA256: receipt, ExitConfirmed: true}, operationRaw, analysisRaw, nil)
}

func (s *HistoryStore) FreezeInherited(owner, run string, parentRef Ref) (FrozenHistory, error) {
	raw, err := s.Get(parentRef)
	if err != nil {
		return FrozenHistory{}, err
	}
	var parent FrozenHistory
	if json.Unmarshal(raw, &parent) != nil || parent.SchemaVersion != "history-freeze.1.0" || parent.OwnerID != owner {
		return FrozenHistory{}, errors.New("frozen history parent owner/contract mismatch")
	}
	envelope, err := s.Get(parent.Envelope)
	if err != nil {
		return FrozenHistory{}, err
	}
	env, err := history.Validate(envelope)
	if err != nil || env.InputHash != parent.InputHash {
		return FrozenHistory{}, errors.New("frozen parent input mismatch")
	}
	var operationRaw, analysisRaw []byte
	if parent.SourceOperation != nil {
		operationRaw, err = s.Get(parent.SourceOperation.Evidence)
		if err != nil {
			return FrozenHistory{}, err
		}
	}
	if parent.AnalysisEnvelope != nil {
		analysisRaw, err = s.Get(*parent.AnalysisEnvelope)
		if err != nil {
			return FrozenHistory{}, err
		}
	}
	return s.freezeHistory(owner, run, envelope, parent.SourceOperation, operationRaw, analysisRaw, &parentRef)
}

func (s *HistoryStore) freezeHistory(owner, run string, raw []byte, operation *HistoryOperation, operationRaw []byte, analysisRaw []byte, parentRef *Ref) (FrozenHistory, error) {
	if !idPattern.MatchString(owner) || !idPattern.MatchString(run) {
		return FrozenHistory{}, errors.New("invalid history owner/run")
	}
	env, err := history.Validate(raw)
	if err != nil {
		return FrozenHistory{}, err
	}
	dataset, err := history.Canonical(env.Object["dataset"])
	if err != nil {
		return FrozenHistory{}, err
	}
	writes := map[string][]byte{}
	ref := func(body []byte) Ref {
		r := Ref{snapshot.Digest(body), len(body)}
		path, _ := s.store.objectPath(r.SHA256)
		writes[path] = body
		return r
	}
	frozen := FrozenHistory{SchemaVersion: "history-freeze.1.0", OwnerID: owner, RunID: run, Company: env.Dataset.Company, InputHash: env.InputHash, EffectiveHash: env.EffectiveHash, ObservedAt: env.Dataset.ObservedAt, MappingVersion: env.Dataset.MappingVersion, DatasetVersion: env.Dataset.Version, Dataset: ref(dataset), Envelope: ref(raw), RawResponses: map[string]Ref{}}
	frozen.ParentReceipt = parentRef
	if operation != nil {
		operation.Evidence = ref(operationRaw)
		frozen.SourceOperation = operation
	}
	if analysisRaw != nil {
		analysis, err := history.ValidateAnalysis(analysisRaw)
		if err != nil {
			return FrozenHistory{}, err
		}
		if analysis.History.InputHash != env.InputHash {
			return FrozenHistory{}, errors.New("analysis/history freeze mismatch")
		}
		frozen.AnalysisInputHash = analysis.InputHash
		analysisRef := ref(analysisRaw)
		frozen.AnalysisEnvelope = &analysisRef
		metadataRaw, err := history.Canonical(analysis.Object["metadata"])
		if err != nil {
			return FrozenHistory{}, err
		}
		metadataRef := ref(metadataRaw)
		frozen.AnalysisMetadata = &metadataRef
		for _, r := range analysis.RawResponses {
			frozen.RawResponses[r.ID] = ref(analysis.RawBodies[r.SHA256])
		}
	}
	for _, r := range env.RawResponses {
		frozen.RawResponses[r.ID] = ref(env.RawBodies[r.SHA256])
	}
	receipt, err := json.Marshal(frozen)
	if err != nil {
		return FrozenHistory{}, err
	}
	frozen.Receipt = ref(receipt)
	receiptPath := filepath.Join(s.store.root, "receipts", snapshot.Digest([]byte(owner)), snapshot.Digest([]byte(run))+".json")
	writes[receiptPath] = receipt
	f, err := s.lock()
	if err != nil {
		return FrozenHistory{}, err
	}
	defer releaseQuota(f)
	if err = s.reserve(writes); err != nil {
		return FrozenHistory{}, err
	}
	paths := make([]string, 0, len(writes))
	for path := range writes {
		if path != receiptPath {
			paths = append(paths, path)
		}
	}
	sort.Strings(paths)
	for _, path := range paths {
		if err = publishObject(path, writes[path]); err != nil {
			return FrozenHistory{}, err
		}
	}
	// The owner/run receipt is the final publication point. Interrupted earlier
	// writes leave counted, unreferenced immutable objects, never success.
	if err = publish(receiptPath, receipt); err != nil {
		return FrozenHistory{}, err
	}
	return frozen, nil
}
