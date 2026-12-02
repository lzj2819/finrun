"""Controlled S5 cancellation fixture; never installed in normal tool images.

No data acquisition or model call is performed here. The original deterministic
financial implementation remains behind a deliberate, observable wait so the
Runtime can demonstrate stopping an actual running calculation container.
"""

import sys
import time

import finrun_tools.metrics as _metrics

_original_calculate = _metrics.calculate


def _controlled_wait(snapshot):
    print("s5_controlled_wait", file=sys.stderr, flush=True)
    time.sleep(60)
    return _original_calculate(snapshot)


_metrics.calculate = _controlled_wait
