"""One newline-delimited request in, one bounded response out; no network I/O."""

from __future__ import annotations

import json
import sys

from .metrics import calculate
from .protocol import MAX_INPUT_BYTES, TOOL_NAMES, ProtocolError, decode_request, response_identity
from .supplemental import calculate as calculate_supplemental
from finrun_agent.reports import ReportValidationError, build_report, render_markdown


def main() -> int:
    request = None
    tool_name = "financial_metrics"
    try:
        if len(sys.argv) != 2 or sys.argv[1] not in TOOL_NAMES:
            raise ProtocolError("UNSUPPORTED_TOOL", "Only registered fixed tool entrypoints are supported")
        tool_name = sys.argv[1]
        raw = sys.stdin.buffer.readline(MAX_INPUT_BYTES + 1)
        if len(raw) > MAX_INPUT_BYTES:
            raise ProtocolError("INPUT_TOO_LARGE", "Request exceeds 1 MiB")
        if not raw or not raw.endswith(b"\n"):
            raise ProtocolError("INVALID_INPUT_FRAME", "Request must be a UTF-8 JSON line ending with newline")
        request = decode_request(raw)
        if request["tool_name"] != tool_name:
            raise ProtocolError("TOOL_IDENTITY_MISMATCH", "Request tool must match the registered entrypoint")
        if tool_name == "financial_metrics":
            result = calculate(request["snapshot"])
        elif tool_name == "validate_report":
            args = request["report_input"]
            report = build_report(request["snapshot"], args["basics"], args["supplemental"], args["claims"], args["metadata"])
            result = {"report": report, "markdown": render_markdown(report)}
        else:
            result = calculate_supplemental(request["snapshot"], tool_name)
        response = {**response_identity(request, tool_name), "status": "ok", "result": result}
        code = 0
    except (ProtocolError, ReportValidationError) as error:
        response = {**response_identity(request, tool_name), "status": "error", "error": {"code": error.code, "message": error.message}}
        print(f"finrun_tools: {error.code}", file=sys.stderr)
        code = 2
    except Exception:
        response = {**response_identity(request, tool_name), "status": "error", "error": {"code": "INTERNAL_TOOL_ERROR", "message": "Fixed financial tool failed"}}
        print("finrun_tools: INTERNAL_TOOL_ERROR", file=sys.stderr)
        code = 3
    # The wire encoding is UTF-8 even on a Windows host with a legacy locale.
    sys.stdout.buffer.write((json.dumps(response, ensure_ascii=False, separators=(",", ":"), allow_nan=False) + "\n").encode("utf-8"))
    sys.stdout.buffer.flush()
    return code


if __name__ == "__main__":
    raise SystemExit(main())
