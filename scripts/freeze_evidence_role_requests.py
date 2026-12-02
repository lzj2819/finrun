"""Freeze actual three-role mock-trace requests, adapter and proposed allowance."""
import copy
from decimal import Decimal
import hashlib
import importlib.metadata
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'python'))
sys.path.insert(0, str(ROOT / 'scripts'))
from compact_evidence_stage5 import pack
from finrun_agent.evidence_role_adapter import capture, OfficialOfflineCounter, canonical, ADAPTER_VERSION
from finrun_agent.evidence_semantic_projection import project_evidence


def load(path):
    return json.loads(path.read_text(encoding='utf8'))


def write(path, value):
    with path.open('xb') as stream:
        stream.write(canonical(value))


def section_catalog(rows, default_document=None):
    groups = {}
    for row in rows:
        sha = row.get('document_sha256', default_document)
        key = (sha, row['heading'])
        groups.setdefault(key, []).append(row)
    prefix = '/html[1]/body[1]/'
    grouped = []
    for (sha, heading), members in groups.items():
        entries, metadata = [], []
        columns = ['read_blocks', 'total_blocks', 'status', 'identification', 'level', 'parent_section']
        for row in members:
            locator = row['locator']
            entries.append([locator[len(prefix):] if locator.startswith(prefix) else locator, locator.startswith(prefix)])
            metadata.append([row.get(key) for key in columns])
        grouped.append({'document_sha256': sha, 'heading': heading,
                        'physical_ranges': [entry + row for entry, row in zip(entries, metadata)]})
    return {'locator_prefix': prefix, 'fields': ['locator', 'prefixed', 'read_blocks', 'total_blocks', 'status', 'identification', 'level', 'parent_section'], 'groups': grouped,
            'scope': 'All physical range locators retained; row fields follow fields list; prepend prefix only when prefixed=true. Character bounds and repeated scope strings are audit-only. Same heading does not assert logical completeness.'}


def project_request(original):
    request = copy.deepcopy(original)
    payload = request['payload']
    if 'sections' in payload:
        payload['sections'] = [section_catalog(doc['sections'], doc['document_sha256']) for doc in payload['sections']]
    if 'coverage' in payload and 'sections' in payload['coverage']:
        payload['coverage']['sections'] = section_catalog(payload['coverage']['sections'])
    catalog = request['payload'].get('evidence')
    if catalog is not None:
        for key, entry in catalog.items():
            if key != entry['document_sha256'] + ':' + entry['block']['block_id']:
                raise ValueError('CATALOG_ID_MISMATCH')
            entry['block'] = project_evidence([entry['block']])[0]
            # The catalog key already binds the exact source identity. These
            # audit/adjacency duplicates remain in the frozen parent request.
            for field in ('evidence_ref', 'document_sha256', 'block_id', 'chunk_sha256',
                          'neighbor_ids', 'parent_locator', 'child_block_ids'):
                entry['block'].pop(field, None)
        request['payload']['evidence_representation'] = 'semantic table cells; no grid or per-cell DOM; original source/audit hash-bound outside model payload'
        request['payload']['citation_rule'] = '引用必须使用evidence目录的完整键；该键是原document_sha256:block_id。原文hash、邻接及完整定位在冻结父请求审计中；不把它们当成待模型判断的财务信息。'
    request['payload'] = {'encoding': 'reversible-dictionary.1',
                          'decode_instructions': 'keys列表保存字段名，data中数字对象键指向keys的零基序号；仅含~键的对象指向strings零基序号，其余值和数组保持原序。递归展开后再解释数值、问题、证据身份和覆盖；unknown不可改为已确认。表格semantic_defaults为默认值，semantic_exceptions按row,column覆盖；原始定位和完整格网保存在审计工件。',
                          'packed': pack(request['payload'])}
    return request


def main():
    output = Path(sys.argv[1])
    output.mkdir(parents=True, exist_ok=False)
    counter, cases = OfficialOfflineCounter(), []
    paths = ['scripts/freeze_evidence_role_requests.py', 'python/finrun_agent/evidence_role_adapter.py',
             'scripts/compact_evidence_stage5.py', 'python/finrun_agent/evidence_workflow_v4.py', 'python/finrun_agent/model.py',
             'python/finrun_agent/evidence_semantic_projection.py', 'contracts/schemas/financial-evidence-workflow.v4.schema.json']
    write(output / 'source-freeze-before.json', {name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest() for name in paths})
    for ticker in ('AAPL', 'MSFT'):
        run = ROOT / 'artifacts/validation/financial-evidence-stages234-20261101-r4' / (ticker + '-run')
        last = load(sorted((run / 'events').glob('*.json'))[-1])
        for number, trace in enumerate(last['state']['trace']):
            role = trace['role']
            target = output / (ticker + '-' + str(number + 1) + '-' + role)
            target.mkdir()
            request = project_request(trace['request'])
            wire, measurement = capture(role, request, counter, trace['reply'])
            measurement.update(company=ticker, parent_request_sha256=trace['request_sha256'],
                               parent_event_sha256=last['sha256'], parent_manifest_sha256=last['manifest_sha256'],
                               historical_model_mode='mock', wire_sha256=hashlib.sha256(wire).hexdigest())
            write(target / 'request.json', request)
            with (target / 'wire.json').open('xb') as stream:
                stream.write(wire)
            write(target / 'measurement.json', measurement)
            cases.append(measurement)
    input_tokens, output_tokens = 4 * 6 * 24000, 4 * 6 * 4096
    cost = (Decimal(input_tokens) * Decimal('0.30') + Decimal(output_tokens) * Decimal('1.20')) / Decimal(1000000)
    proposal = {'scope_proposal': 'financial-evidence-development-bc-20261102-role1',
                'status': 'frozen_proposal_not_authorized_or_live_executable', 'amount_approved': False,
                'live_execution_allowed': False, 'adapter_version': ADAPTER_VERSION,
                'model_alias': 'deepseek-flash', 'expected_published_model_version': 'DeepSeek-V4.1-Flash-1017',
                'runs': [{'company': t, 'arm': a} for t in ('AAPL', 'MSFT') for a in ('B', 'C')],
                'per_run': {'sends': 6, 'active_seconds': 600, 'tools': 32, 'searches': 8, 'reads': 12},
                'per_send': {'wire_bytes': 524288, 'input_tokens': 24000, 'max_output_tokens': 4096, 'sdk_retries': 0},
                'aggregate': {'sends': 24, 'input_tokens': input_tokens, 'output_tokens': output_tokens},
                'proposed_allowance_usd': '0.30', 'theoretical_peak_cache_miss_cost_usd': str(cost),
                'pricing': {'checked_date': '2026-11-02', 'input_usd_per_million': '0.30', 'output_usd_per_million': '1.20',
                            'source': 'https://api-docs.deepseek.com/quick_start/pricing/'},
                'provider_hard_spend_cap_guaranteed': False,
                'limitations': ['This is a fee estimate assuming the admitted billed input matches the token allowance; server tokenizer equivalence not verified.',
                               'All traces remain historical mock outputs, not new live model results.',
                               'Full B chapters may still fail capacity; do not substitute MDA-only results for B.',
                               'The existing live workflow gate remains closed. This adapter is offline-only.',
                               'Revision/supplement requests depend on future model replies; rules and pins, not unknown future bytes, can be frozen.',
                               'Eligibility must be resolved before asking for approval; old scopes or balances cannot be reused.'],
                'dependencies': {name: importlib.metadata.version(name) for name in ('openai', 'httpx', 'tokenizers', 'jinja2', 'jsonschema')},
                'role_captures': cases}
    write(output / 'allowance-proposal.json', proposal)
    print(json.dumps({'captured': len(cases), 'locally_within_limits': sum(c['capacity_passed_locally'] for c in cases),
                      'proposed_usd': '0.30', 'approved': False}))


if __name__ == '__main__':
    main()
