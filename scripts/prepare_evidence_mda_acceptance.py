"""Freeze a separately named current-MDA B/C experiment and executable inputs."""
import copy
import hashlib
import importlib.metadata
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'python'), str(ROOT / 'scripts')]
from finrun_agent.evidence_research_experimental import canonical, digest, baseline_questions
from finrun_agent.evidence_acceptance import ACCEPTANCE_VERSION
from finrun_agent.evidence_acceptance_projection import project_request
from finrun_agent.evidence_role_adapter import OfficialOfflineCounter, capture
from finrun_data.sec_retrieval_v4 import RetrievalSession, item_number
from run_task_report_mock_v2 import fixture_claims


def load(path): return json.loads(path.read_text(encoding='utf8'))
def write(path, obj):
    with path.open('xb') as stream: stream.write(canonical(obj))


def main():
    out = Path(sys.argv[1]).resolve()
    out.mkdir(parents=True, exist_ok=False)
    if not out.is_relative_to(ROOT): raise ValueError('OUTPUT_OUTSIDE_REPOSITORY')
    counter, cases, inputs, results = OfficialOfflineCounter(), [], {}, []
    def pin(path):
        path = path.resolve()
        raw = path.read_bytes()
        inputs[path.relative_to(ROOT).as_posix()] = hashlib.sha256(raw).hexdigest()
    paths = ['scripts/prepare_evidence_mda_acceptance.py', 'scripts/evidence_acceptance_runner.py',
             'python/finrun_agent/evidence_acceptance.py', 'python/finrun_agent/evidence_acceptance_projection.py',
             'python/finrun_agent/evidence_mda_alias_projection.py', 'python/finrun_agent/evidence_role_adapter.py',
             'python/finrun_agent/evidence_workflow_v4.py', 'python/finrun_agent/evidence_semantic_projection.py',
             'python/finrun_agent/evidence_run_store.py', 'python/finrun_agent/evidence_research_experimental.py',
             'python/finrun_agent/model.py', 'python/finrun_data/sec_retrieval_v4.py', 'python/finrun_data/sec_evidence_v4.py',
             'python/finrun_data/sec_evidence_search.py', 'scripts/run_task_report_mock_v2.py',
             'contracts/schemas/financial-evidence-workflow.v4.schema.json',
             'artifacts/validation/financial-evidence-provider-capacity-20261102-r1/official-tokenizer.zip']
    for path in paths: pin(ROOT / path)
    for ticker in ('AAPL', 'MSFT'):
        run = ROOT / 'artifacts/validation/financial-evidence-stages234-20261101-r4' / (ticker + '-run')
        pin(run / 'manifest.json')
        manifest = load(run / 'manifest.json')
        indices = []
        for row in manifest['indices']:
            path = run / row['path']; pin(path)
            index = load(path)
            if digest(index) != row['sha256']: raise ValueError('FROZEN_INDEX_CHANGED')
            indices.append(index)
            row['path'] = path.relative_to(ROOT).as_posix()
        for document in manifest['documents']:
            pin(ROOT / document['raw_path'])
            if hashlib.sha256((ROOT / document['raw_path']).read_bytes()).hexdigest() != document['raw_sha256']:
                raise ValueError('FROZEN_DOCUMENT_CHANGED')
        current = max(manifest['documents'], key=lambda d: d['report_period'])
        sha = current['raw_sha256']
        index = next(d for d in indices if d['document_sha256'] == sha)
        sections = [s for s in index['sections'] if item_number(s['heading']) == '7']
        if not sections or any(a['source_end'] != b['source_start'] for a, b in zip(sections, sections[1:])):
            raise ValueError('CURRENT_MDA_NOT_PHYSICALLY_CONTIGUOUS')
        blocks = [b for b in index['blocks'] if any(b['source_start'] < s['source_end'] and b['source_end'] > s['source_start'] for s in sections)]
        allowed = [[sha, b['block_id']] for b in blocks]
        session = RetrievalSession(indices, manifest['frozen']['index_hashes'], manifest['frozen']['document_periods'],
                   fiscal_years={d['raw_sha256']: d['fiscal_year'] for d in manifest['documents']})
        session.read_ids.update(tuple(x) for x in allowed)  # Offline payload preparation, not runtime proof.
        catalog = session.catalog()
        claims = fixture_claims(manifest['facts'], manifest['calculations'], catalog, manifest['documents'], [])
        manifest['sections'] = [{'document_sha256': sha, 'sections': sections}]
        manifest['frozen']['model_version'] = 'DeepSeek-V4.1-Flash-1017'
        manifest['frozen']['tokenizer_identity'] = 'official-v4-zip-e7310d1dafe0a86d8a5629fe78a7c763760f651db9b8682718a1781dcd6fe495-provisional'
        questions = baseline_questions(manifest['facts'], manifest['frozen']['document_periods'])
        for arm in ('B_current_MDA', 'C_current_MDA'):
            cases.append({'run_id': ticker + '-' + arm, 'company': ticker, 'arm': arm,
                          'manifest': copy.deepcopy(manifest), 'allowed': allowed, 'current_sha256': sha,
                          'bulk_source_bytes': len(canonical(blocks)), 'preparation_bound_bytes': 16 * 1024 * 1024})
        dest = out / ticker; dest.mkdir()
        for role in ('planner', 'analyst', 'reviewer'):
            payload = {'facts': manifest['facts'], 'calculations': manifest['calculations'], 'documents': manifest['documents'],
                       'comparability': manifest['comparability'], 'questions': questions}
            payload['operation_constraints'] = {'document_sha256': sha, 'search_section': 'Item 7',
                'allowed_operations': ['search', 'read_context', 'get_table'],
                'scope': 'Only current MDA explanations; two-period program numbers remain frozen. Other chapters and read_section are outside this acceptance tool scope.'}
            if role == 'planner':
                payload.update(sections=manifest['sections'], document_periods=manifest['frozen']['document_periods'])
            else:
                payload['evidence'] = catalog
                if role == 'analyst': payload.update(previous_claims=[], review=None, tool_results=[], coverage={'scope': 'complete current MDA'})
                else: payload.update(claims=claims, coverage={'scope': 'complete current MDA'})
            request = {'version': manifest['version'], 'role': role, 'frozen': manifest['frozen'], 'payload': payload}
            projected, aliases = project_request(request)
            wire, measured = capture(role, projected, counter)
            measured.update(company=ticker, scope='full current MDA, fixture reviewer claims; dynamic replies checked separately')
            write(dest / (role + '-aliases.json'), aliases)
            write(dest / (role + '-wire.json'), json.loads(wire))
            write(dest / (role + '-measurement.json'), measured)
            results.append(measured)
    for path in out.rglob('*.json'): pin(path)
    ready = all(r['capacity_passed_locally'] for r in results)
    pack = {'acceptance_version': ACCEPTANCE_VERSION, 'scope_id': 'evidence-current-mda-bc-20261102-' + out.name,
            'experiment': 'B_current_MDA versus C_current_MDA; original B_full remains not_applicable_capacity',
            'ready_for_approval': ready, 'approved': False, 'allowance_usd': '0.30',
            'limits': {'runs': 4, 'sends': 24, 'per_run_sends': 6, 'active_seconds_per_run': 600,
                       'tools_per_run': 32, 'searches_per_run': 8, 'reads_per_run': 12,
                       'request_bytes': 524288, 'input_tokens': 24000, 'output_tokens': 4096,
                       'response_bytes': 2097152, 'sdk_retries': 0},
            'dependencies': {name: importlib.metadata.version(name) for name in ('openai', 'httpx', 'tokenizers', 'jinja2', 'jsonschema')},
            'model_alias': 'deepseek-flash', 'published_model_version': 'DeepSeek-V4.1-Flash-1017',
            'admission': 'official local chat-template tokenizer; exact wire bytes; usage checked after response; no retry after unknown',
            'billing': {'input_peak_usd_per_million': '0.30', 'output_peak_usd_per_million': '1.20',
                        'theoretical_max_usd': '0.2907648', 'provider_hard_spend_cap': False,
                        'source': 'https://api-docs.deepseek.com/quick_start/pricing/'},
            'risks_to_approve': ['current MDA only; not full two-filings narrative or full Item8 research',
                                 'official v4 offline tokenizer equivalence to serving V4.1 and alias revision is not independently verified',
                                 'financial correctness and model understanding of compact spans remain to be measured',
                                 'conservative fee reservation may stop early; no promise that every run succeeds',
                                 'local trusted-directory scope ledger, not production Go/PostgreSQL ownership or billing enforcement'],
            'cases': cases, 'measurements': results,
            'files': [{'path': path, 'sha256': inputs[path]} for path in sorted(inputs)]}
    write(out / 'pack.json', pack)
    write(out / 'seal.json', {'pack_sha256': digest(pack)})
    write(out / 'approval-template.json', {'pack_sha256': digest(pack), 'scope_id': pack['scope_id'], 'allowance_usd': '0.30',
                                         'mode': 'live', 'approved': False, 'confirmation_record': None})
    print(json.dumps({'ready_for_approval': ready, 'pack_sha256': digest(pack), 'measurements':
                      [(r['company'], r['role'], r['offline_tokens']) for r in results]}))


if __name__ == '__main__': main()
