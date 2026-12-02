// finrun-history is an operator/validation entry for the trusted history core.
// The public owner-scoped web API is implemented separately by runtimeapp.
package main

import (
	"context"
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"io"
	"os"
	"os/signal"
	"time"

	"finrun/internal/artifacts"
	"finrun/internal/dataapi"
	"finrun/internal/history"
)

func main() {
	if err := run(); err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
}
func run() error {
	base := flag.String("url", "http://127.0.0.1:18091", "trusted local data service")
	market := flag.String("market", "CN", "CN/HK/US")
	code := flag.String("code", "", "security code")
	root := flag.String("artifacts", "artifacts/history-integration", "artifact root")
	owner := flag.String("owner", "validation-owner", "trusted operator owner")
	runID := flag.String("run", "", "unique run identifier")
	refresh := flag.Bool("refresh", false, "force refresh")
	version := flag.String("version", "", "explicit observed history version")
	analysis := flag.Bool("analysis", false, "include verified identity/fiscal metadata")
	validateFile := flag.String("validate-file", "", "validate an offline history/analysis envelope without network")
	planFile := flag.String("plan-file", "", "exclusively create a verified analysis input from validate-file")
	flag.Parse()
	if *validateFile != "" {
		f, err := os.Open(*validateFile)
		if err != nil {
			return err
		}
		defer f.Close()
		raw, err := io.ReadAll(io.LimitReader(f, history.MaxEnvelopeBytes+1))
		if err != nil {
			return err
		}
		var kind struct {
			Version string `json:"schema_version"`
		}
		if err = json.Unmarshal(raw, &kind); err != nil {
			return err
		}
		if kind.Version == "history-analysis-envelope.1.0" {
			envelope, err := history.ValidateAnalysis(raw)
			if err != nil {
				return err
			}
			if *planFile != "" {
				plan, err := history.BuildAnalysis(envelope)
				if err != nil {
					return err
				}
				raw, err := json.Marshal(plan)
				if err != nil {
					return err
				}
				out, err := os.OpenFile(*planFile, os.O_WRONLY|os.O_CREATE|os.O_EXCL, 0600)
				if err != nil {
					return err
				}
				defer out.Close()
				if _, err = out.Write(raw); err != nil {
					return err
				}
			}
			return json.NewEncoder(os.Stdout).Encode(map[string]any{"result": "pass", "analysis_input_hash": envelope.InputHash, "eligibility": envelope.Metadata.Eligibility.State, "periods": len(envelope.History.Dataset.Periods)})
		}
		envelope, err := history.Validate(raw)
		if err != nil {
			return err
		}
		return json.NewEncoder(os.Stdout).Encode(map[string]any{"result": "pass", "input_hash": envelope.InputHash, "periods": len(envelope.Dataset.Periods)})
	}
	if *runID == "" || *code == "" {
		return errors.New("run and code are required")
	}
	client, err := dataapi.New(*base, os.Getenv("FINRUN_DATA_TOKEN"))
	if err != nil {
		return err
	}
	store, err := artifacts.NewHistoryStore(*root)
	if err != nil {
		return err
	}
	ctx, stop := signal.NotifyContext(context.Background(), os.Interrupt)
	defer stop()
	ctx, deadline := context.WithTimeout(ctx, 145*time.Second)
	defer deadline()
	if err = client.Connect(ctx); err != nil {
		return err
	}
	input := dataapi.HistoryInput{Market: *market, Code: *code, Refresh: *refresh, Version: *version}
	id := "history." + *runID
	begin, get, cancelOperation := client.BeginHistory, client.GetHistory, client.CancelHistory
	if *analysis {
		begin, get, cancelOperation = client.BeginHistoryAnalysis, client.GetHistoryAnalysis, client.CancelHistoryAnalysis
	}
	view, err := begin(ctx, id, input, 120)
	if err != nil {
		return err
	}
	for !dataapi.Terminal(view) {
		select {
		case <-ctx.Done():
			cleanup, cancel := context.WithTimeout(context.Background(), 25*time.Second)
			defer cancel()
			view, err = cancelOperation(cleanup, id, input)
			for err == nil && !dataapi.Terminal(view) {
				time.Sleep(150 * time.Millisecond)
				view, err = get(cleanup, id, input)
			}
			if err != nil {
				return fmt.Errorf("history cancellation/exit remains UNKNOWN: %w", err)
			}
		case <-time.After(150 * time.Millisecond):
			view, err = get(ctx, id, input)
			if err != nil {
				return err
			}
		}
	}
	finish, cancel := context.WithTimeout(context.Background(), 20*time.Second)
	defer cancel()
	if view.Status != "completed" {
		ref, e := store.Put(view.Raw)
		if e != nil {
			return e
		}
		if e = client.Ack(finish, view); e != nil {
			return e
		}
		_ = json.NewEncoder(os.Stdout).Encode(map[string]any{"status": view.Status, "operation_id": id, "instance_id": view.InstanceID, "exit_confirmed": true, "acked": true, "diagnostics_ref": ref})
		return errors.New("history source operation did not complete; retained terminal diagnostics")
	}
	freeze := store.FreezeHistoryOperation
	if *analysis {
		freeze = store.FreezeAnalysisOperation
	}
	frozen, err := freeze(*owner, *runID, view.Raw)
	if err != nil {
		return err
	}
	if err = client.Ack(finish, view); err != nil {
		return err
	}
	ack := map[string]any{"schema_version": "history-ack.1.0", "operation_id": id, "instance_id": view.InstanceID, "receipt_sha256": view.ReceiptSHA256, "frozen_receipt": frozen.Receipt, "acked": true}
	ackRaw, _ := json.Marshal(ack)
	ackRef, err := store.Put(ackRaw)
	if err != nil {
		return err
	}
	used, err := store.Usage()
	if err != nil {
		return err
	}
	return json.NewEncoder(os.Stdout).Encode(map[string]any{"status": "completed", "operation_id": id, "instance_id": view.InstanceID, "exit_confirmed": true, "acked": true, "frozen": frozen, "receipt_ref": frozen.Receipt, "ack_ref": ackRef, "storage_used": used})
}
