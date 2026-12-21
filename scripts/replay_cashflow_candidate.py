"""Re-run an isolated public pilot's fixed publication effect without external calls."""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'python'))

from finrun_agent.investigation_v1.effects import MAX_EFFECT_INPUT, execute
from finrun_agent.research_validation import document_hash
from finrun_tools.history import strict_json

REPLAY_VERSION = 'cashflow-pilot-candidate-replay.1'
EFFECT = 'investigation_validate_candidate'
INPUT_NAME = re.compile(r'^cashflow-(mock|live)-candidate-input[.]json$')
ERROR_CODE = re.compile(r'^[A-Z][A-Z0-9_]{0,63}$')
UNAVAILABLE = {'not_reached', 'ledger_unavailable', 'candidate_frame_unavailable', 'candidate_frame_refused'}


def read_local(path: Path, maximum: int) -> bytes:
    if path.is_symlink() or not path.is_file() or not 0 < path.stat().st_size <= maximum:
        raise ValueError('REPLAY_LOCAL_FILE_INVALID')
    with path.open('rb') as stream:
        raw = stream.read(maximum + 1)
    if len(raw) > maximum:
        raise ValueError('REPLAY_LOCAL_FILE_INVALID')
    return raw


def error_code(error: Exception) -> str:
    code = getattr(error, 'code', 'INVESTIGATION_' + type(error).__name__.upper())
    if isinstance(error, KeyError) and error.args and isinstance(error.args[0], str):
        code = 'INVESTIGATION_MISSING_' + error.args[0].upper()
    return code if isinstance(code, str) and ERROR_CODE.fullmatch(code) else 'INVESTIGATION_EFFECT_REJECTED'


def replay(manifest_path: Path) -> dict:
    manifest = strict_json(read_local(manifest_path, 16 << 10))
    if manifest.get('schema_version') != REPLAY_VERSION:
        raise ValueError('REPLAY_MANIFEST_INVALID')
    summary = {'run_id': manifest['run_id'], 'scope': 'candidate_effect_only', 'external_model_calls': 0,
               'external_source_requests': 0}
    status = manifest['status']
    if status in UNAVAILABLE:
        return summary | {'status': status, 'trace_file': manifest['trace_file']}
    name = manifest.get('effect_input_file', '')
    if status != 'captured' or not isinstance(name, str) or not INPUT_NAME.fullmatch(name):
        raise ValueError('REPLAY_MANIFEST_INVALID')
    raw = read_local(manifest_path.with_name(name), MAX_EFFECT_INPUT)
    input_hash = sha256(raw).hexdigest()
    if input_hash != manifest.get('effect_input_hash'):
        raise ValueError('REPLAY_INPUT_HASH_MISMATCH')
    payload = strict_json(raw)
    if (payload.get('tool_name') != EFFECT or payload.get('call_id') != manifest['run_id'] + '.' + EFFECT
            or payload.get('analysis_input', {}).get('provenance', {}).get('source_mode') != 'online'
            or payload.get('analysis_input', {}).get('report_anchor', {}).get('question_id') != 'cashflow_r03'):
        raise ValueError('REPLAY_INPUT_SCOPE_MISMATCH')
    summary['effect_input_hash'] = input_hash
    expected_code = manifest.get('expected_effect_error')
    expected_content = manifest.get('expected_content_hash')
    expected_markdown = manifest.get('expected_markdown_sha256')
    try:
        result = execute(EFFECT, payload)['result']
    except Exception as error:
        actual_code = error_code(error)
        if (expected_code and actual_code != expected_code) or expected_content or expected_markdown:
            raise ValueError('REPLAY_OUTPUT_MISMATCH') from None
        outcome = 'verified_failure' if expected_code else 'unverified_failure'
        return summary | {'status': outcome, 'effect_error': actual_code}
    if expected_code:
        raise ValueError('REPLAY_OUTPUT_MISMATCH')
    report = result['report']
    unsigned = {key: value for key, value in report.items() if key != 'content_hash'}
    content = document_hash(unsigned)
    markdown = sha256(result['markdown'].encode('utf-8')).hexdigest()
    if (content != report.get('content_hash') or expected_content and content != expected_content
            or expected_markdown and markdown != expected_markdown):
        raise ValueError('REPLAY_OUTPUT_MISMATCH')
    outcome = 'verified' if expected_content and expected_markdown else 'replayed_without_original_result'
    return summary | {'status': outcome, 'content_hash': content, 'markdown_sha256': markdown}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('manifest', type=Path)
    args = parser.parse_args()
    try:
        result = replay(args.manifest)
    except Exception as error:
        parser.error(str(error) if type(error) is ValueError and ERROR_CODE.fullmatch(str(error)) else 'REPLAY_FAILED')
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))


if __name__ == '__main__':
    main()
