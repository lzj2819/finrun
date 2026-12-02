package artifacts

import (
	"encoding/base64"
	"encoding/json"
	"errors"
	"fmt"

	"finrun/internal/snapshot"
)

type RawResponse struct {
	ID         string `json:"id"`
	BodyBase64 string `json:"body_base64"`
	SHA256     string `json:"sha256"`
	Bytes      int    `json:"bytes"`
}
type Evidence struct {
	ID        string  `json:"id"`
	RawSHA256 string  `json:"raw_response_sha256"`
	Field     string  `json:"raw_field"`
	Period    string  `json:"report_date"`
	Value     *string `json:"value_decimal"`
}
type Envelope struct {
	SchemaVersion string          `json:"schema_version"`
	Snapshot      json.RawMessage `json:"snapshot"`
	InputHash     string          `json:"input_hash"`
	EffectiveHash string          `json:"effective_hash"`
	Evidence      []Evidence      `json:"evidence"`
	RawResponses  []RawResponse   `json:"raw_responses"`
}
type Frozen struct {
	SchemaVersion string         `json:"schema_version"`
	OwnerID       string         `json:"owner_id"`
	RunID         string         `json:"run_id"`
	SourceMode    string         `json:"source_mode"`
	InputHash     string         `json:"input_hash"`
	EffectiveHash string         `json:"effective_hash"`
	Snapshot      Ref            `json:"snapshot"`
	Envelope      Ref            `json:"envelope"`
	RawResponses  map[string]Ref `json:"raw_responses"`
	Receipt       Ref            `json:"receipt"`
}

// FreezeOnline first verifies the complete envelope. Validation never publishes
// a run receipt. Successfully written but unreferenced content objects are safe
// orphans, not a committed business snapshot.
func (s *Store) FreezeOnline(owner, run string, raw []byte) (Frozen, error) {
	obj, err := snapshot.DecodeObject(raw)
	if err != nil {
		return Frozen{}, err
	}
	var env Envelope
	if err = json.Unmarshal(raw, &env); err != nil {
		return Frozen{}, err
	}
	if env.SchemaVersion != "0.2.0" || !digestPattern.MatchString(env.InputHash) || !digestPattern.MatchString(env.EffectiveHash) {
		return Frozen{}, errors.New("unsupported source envelope")
	}
	snap, err := snapshot.DecodeObject(env.Snapshot)
	if err != nil {
		return Frozen{}, err
	}
	if err = snapshot.Validate(snap, true); err != nil {
		return Frozen{}, err
	}
	inputHash, err := snapshot.Hash(snap)
	if err != nil || inputHash != env.InputHash {
		return Frozen{}, errors.New("snapshot input hash mismatch")
	}
	projection, err := snapshot.EffectiveProjection(snap)
	if err != nil {
		return Frozen{}, err
	}
	effectiveHash, err := snapshot.Hash(projection)
	if err != nil || effectiveHash != env.EffectiveHash {
		return Frozen{}, errors.New("effective value hash mismatch")
	}
	// Metadata is retained in the full immutable envelope, not silently dropped
	// by the typed projection above.
	for _, key := range []string{"company_metadata", "announcement", "source_version"} {
		m, ok := obj[key].(map[string]any)
		if !ok || len(m) == 0 {
			return Frozen{}, fmt.Errorf("missing %s evidence", key)
		}
	}
	company:=snap["company"].(map[string]any);metadata:=obj["company_metadata"].(map[string]any);announcement:=obj["announcement"].(map[string]any);version:=obj["source_version"].(map[string]any)
	for _,key:=range []string{"code","exchange","name"}{if metadata[key]!=company[key]{return Frozen{},errors.New("company metadata differs from snapshot identity")}}
	if metadata["security_category"]!="A股"||metadata["company_type"]!="4"{return Frozen{},errors.New("unverified company support scope")}
	period,ok:=announcement["period"].(map[string]any);if !ok{return Frozen{},errors.New("missing announcement report period")}
	currentPeriod:=snap["current"].(map[string]any)["period"].(map[string]any)
	for _,key:=range []string{"start","end","type"}{if period[key]!=currentPeriod[key]{return Frozen{},errors.New("announcement period differs from snapshot")}}
	annID,ok:=announcement["announcement_id"].(string)
	if !ok||annID==""||announcement["is_revision"]!=false||announcement["is_full_report"]!=true||announcement["latest_status"]!="source_confirmed_latest"||version["announcement_id"]!=annID||version["period_end"]!=period["end"]{return Frozen{},errors.New("announcement latest/revision/version evidence is inconsistent")}
	if len(env.RawResponses) == 0 || len(env.RawResponses) > 32 {
		return Frozen{}, errors.New("invalid raw response count")
	}
	rawIDs := map[string][]byte{}
	rawHashes := map[string]bool{}
	total := 0
	for _, r := range env.RawResponses {
		if !idPattern.MatchString(r.ID) || !digestPattern.MatchString(r.SHA256) {
			return Frozen{}, errors.New("invalid raw response identity")
		}
		if _, exists := rawIDs[r.ID]; exists {
			return Frozen{}, errors.New("duplicate raw response id")
		}
		body, err := base64.StdEncoding.Strict().DecodeString(r.BodyBase64)
		if err != nil {
			return Frozen{}, errors.New("invalid raw response encoding")
		}
		total += len(body)
		if len(body) > 1<<20 || total > 8<<20 || len(body) != r.Bytes || snapshot.Digest(body) != r.SHA256 {
			return Frozen{}, errors.New("raw response hash/size mismatch")
		}
		rawIDs[r.ID] = body
		rawHashes[r.SHA256] = true
	}
	if len(env.Evidence) == 0 || len(env.Evidence) > 256 {
		return Frozen{}, errors.New("invalid evidence count")
	}
	evidence := map[string]Evidence{}
	for _, e := range env.Evidence {
		if !idPattern.MatchString(e.ID) || !rawHashes[e.RawSHA256] || e.Field == "" {
			return Frozen{}, errors.New("unbound evidence")
		}
		if _, exists := evidence[e.ID]; exists {
			return Frozen{}, errors.New("duplicate evidence id")
		}
		evidence[e.ID] = e
	}
	for _, which := range []string{"current", "previous"} {
		b := snap[which].(map[string]any)
		fields := b["fields"].(map[string]any)
		period := b["period"].(map[string]any)["end"].(string)
		for _, key := range snapshot.Fields {
			f := fields[key].(map[string]any)
			if f["value_decimal"] == nil {
				continue
			}
			id := f["source_ref"].(string)
			e, exists := evidence[id]
			if !exists || e.Value == nil || *e.Value != f["value_decimal"] || e.Period != period {
				return Frozen{}, errors.New("snapshot value/period is not bound to its evidence")
			}
		}
	}
	frozen := Frozen{SchemaVersion: "0.2.0", OwnerID: owner, RunID: run, SourceMode: "online", InputHash: inputHash, EffectiveHash: effectiveHash, RawResponses: map[string]Ref{}}
	canonical, _ := snapshot.Canonical(snap)
	if frozen.Snapshot, err = s.Put(canonical); err != nil {
		return Frozen{}, err
	}
	if frozen.Envelope, err = s.Put(raw); err != nil {
		return Frozen{}, err
	}
	for id, body := range rawIDs {
		ref, err := s.Put(body)
		if err != nil {
			return Frozen{}, err
		}
		frozen.RawResponses[id] = ref
	}
	receiptBytes, err := json.Marshal(frozen)
	if err != nil {
		return Frozen{}, err
	}
	if frozen.Receipt, err = s.Receipt(owner, run, receiptBytes); err != nil {
		return Frozen{}, err
	}
	return frozen, nil
}
