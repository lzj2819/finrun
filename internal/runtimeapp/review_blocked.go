package runtimeapp

import (
	"context"
	"errors"
	"fmt"
	"os"

	"finrun/internal/artifacts"
	"finrun/internal/taskstore"
)

// projectReviewBlocked makes a review stop visible (附H #4): the reviewer's
// objections are journalled as a run event so a human can see WHY the run
// stopped. Display-only — the stop semantics and the unpublished report are
// unchanged.
func (r *Runtime) projectReviewBlocked(ctx context.Context, a taskstore.Attempt) {
	ref, size, err := r.tasks.LatestReviewerDecision(ctx, a.Run.OwnerID, a.RunID)
	if err != nil {
		fmt.Fprintf(os.Stderr, "review blocked projection skipped: no reviewer decision (%v)\n", err)
		return
	}
	raw, err := r.files.Get(artifacts.Ref{SHA256: ref, Size: size})
	if err != nil {
		fmt.Fprintf(os.Stderr, "review blocked projection skipped: artifact unreadable (%v)\n", err)
		return
	}
	payload, err := taskstore.MarshalReviewObjections(raw)
	if err != nil {
		fmt.Fprintf(os.Stderr, "review blocked projection skipped: unparsable review document (%v)\n", err)
		return
	}
	if err = r.tasks.RecordReviewBlocked(ctx, a.Run.OwnerID, a.RunID, payload); err != nil && !errors.Is(err, taskstore.ErrNotFound) {
		fmt.Fprintf(os.Stderr, "review blocked projection failed: %v\n", err)
	}
}
