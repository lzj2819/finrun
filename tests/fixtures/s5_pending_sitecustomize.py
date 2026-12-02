"""Append-only extension for the separate S5 model-pending validation image.

The builder appends this file to the unchanged three-profile overlay. The
controlled model still creates no SDK and performs no external network call.
"""

_pending_complete_previous = _model.DeepSeekModel.complete
_pending_gated_previous = _workflow.gated_model
_pending_held = False


async def _pending_complete(self, request):
    global _pending_held
    if getattr(self, "_pending_epoch", False) and not _pending_held:
        _pending_held = True
        # gated_model has already persisted model_begin. No response has been
        # produced or model_finish sent; a process loss leaves outcome unknown.
        sys.stderr.write(json.dumps({"component": "controlled-agent", "event": "pending_model_window", "profile": "model_pending", "epoch": 1}) + "\n")
        sys.stderr.flush()
        await asyncio.sleep(60)
    return await _pending_complete_previous(self, request)


async def _pending_gated_model(state, context, step, hashed, request):
    context.model._pending_epoch = _epoch(context) == 1
    return await _pending_gated_previous(state, context, step, hashed, request)


_model.DeepSeekModel.complete = _pending_complete
_workflow.gated_model = _pending_gated_model
