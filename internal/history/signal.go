package history

import (
	"errors"
)

// signalFactKeys mirrors history_model.SIGNAL_FACT_KEYS: only business meaning
// participates (values, availability, currency/unit, period alignment).
// Provenance spellings such as SDK version, source field and label names never
// enter the signal, so they cannot mint new monitor versions.
var signalFactKeys = []string{"value_decimal", "missing_reason", "currency", "amount_unit", "period_basis", "period_start", "period_end"}

// SignalHash is the Go mirror of history_model.signal_hash over a decoded
// dataset object. The envelope carries it optionally; both languages must
// derive the identical digest from the identical dataset.
func SignalHash(dataset map[string]any) (string, error) {
	rows, ok := dataset["periods"].([]any)
	if !ok {
		return "", errors.New("invalid history periods")
	}
	projectedPeriods := make([]any, 0, len(rows))
	for _, row := range rows {
		p, ok := row.(map[string]any)
		if !ok {
			return "", errors.New("invalid history period")
		}
		fields, ok := p["fields"].(map[string]any)
		if !ok {
			return "", errors.New("invalid history fields")
		}
		projectedFields := map[string]any{}
		for name, v := range fields {
			f, ok := v.(map[string]any)
			if !ok {
				return "", errors.New("invalid history fact")
			}
			entry := map[string]any{}
			for _, key := range signalFactKeys {
				if value, present := f[key]; present {
					entry[key] = value
				}
			}
			projectedFields[name] = entry
		}
		reportType, _ := p["report_type"].(string)
		projectedPeriods = append(projectedPeriods, map[string]any{"period_end": p["period_end"], "report_type": reportType, "fields": projectedFields})
	}
	return Hash(map[string]any{"schema_version": "history-signal.1.0", "mapping_version": dataset["mapping_version"], "periods": projectedPeriods})
}
