"""Read one ephemeral bootstrap frame and execute the bounded S3 driver."""
from __future__ import annotations

import json
import sys

from .driver import WorkerError, read_bootstrap, run


def main() -> int:
    try:
        bootstrap = read_bootstrap(sys.stdin.buffer)
        result = run(bootstrap)
        sys.stdout.write(json.dumps(result, separators=(",", ":"), ensure_ascii=True) + "\n")
        sys.stdout.flush()
        return 0
    except WorkerError as exc:
        # Neither exception text nor server response/URL/token is logged.
        sys.stderr.write(json.dumps({"component": "worker", "error_code": exc.code}) + "\n")
        return 1
    except Exception:
        sys.stderr.write('{"component":"worker","error_code":"WORKER_INTERNAL"}\n')
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
