"""Offline fixed-retrieval comparison for the verified 601668 R-03 pilot."""
from __future__ import annotations

import argparse
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import sys
from types import SimpleNamespace
from zipfile import BadZipFile, ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'python'))

from finrun_agent.investigation import EvidencePack
from finrun_agent.model import canonical
from finrun_tools.history import strict_json

VALIDATION = ROOT / 'artifacts/validation'
SAMPLE = VALIDATION / 'cashflow-real-cn-601668-20261202'
REFERENCE_RUN = VALIDATION / 'agent-a1-acceptance-20261202T131633Z-801d9d'
BASELINE_QUERY = '经营活动产生的现金流量净额 变动情况 主要原因'
QUESTION = 'cashflow_r03'
ASPECTS = ('cashflow_change', 'profit_divergence')
MAX_REPORT_BYTES = 16 << 20


def require(condition, description):
    if not condition:
        raise ValueError(description)


def json_file(path, *, optional=False):
    if optional and not path.is_file():
        return None
    return strict_json(path.read_bytes())


def sample_context(registry=None):
    manifest = json_file(SAMPLE / 'sample-manifest-v3.json')
    filing, gold, envelope = (manifest[name] for name in ('filing', 'pre_model_labels', 'financial_envelope'))
    for path, expected in ((SAMPLE / filing['path'], filing['sha256']),
                           (SAMPLE / gold['path'], gold['sha256']),
                           (ROOT / envelope['path'], envelope['sha256'])):
        require(sha256(path.read_bytes()).hexdigest() == expected, f'frozen digest mismatch: {path.name}')
    reference_manifest = json_file(REFERENCE_RUN / 'manifest.json')
    seal = recorded_artifact(REFERENCE_RUN, 'cashflow-input-manifest.json', reference_manifest)
    pack_name = f"CN-{manifest['code']}-{manifest['period_end']}-{seal['snapshot_sha256']}.json"
    reference_pack = recorded_artifact(REFERENCE_RUN, 'registry/' + pack_name, reference_manifest)
    pack = json_file(registry) if registry is not None else reference_pack
    document, = pack['documents']
    source, = pack['manifests']
    require(pack['identity']['code'] == manifest['code'] and pack['identity']['market'] == 'CN'
            and pack['identity']['source_company_id'] == seal['company']['source_company_id']
            and pack['provenance']['source_mode'] == 'online' and source['report_period'] == manifest['period_end']
            and source['source']['official_url'] == filing['url']
            and source['document_sha256'] == document['document_sha256'] == filing['sha256']
            and pack['documents'] == reference_pack['documents'],
            'registry is not the frozen pilot filing')
    return manifest, pack, seal


def reference_pages(refs, blocks):
    return sorted({blocks[ref]['page_number'] for ref in refs if ref in blocks})


def fixed_retrieval(sample, pack):
    frozen = json_file(SAMPLE / 'retrieval-baseline.json')
    filing = sample['filing']['sha256']
    require(frozen['query'] == BASELINE_QUERY and frozen['filing_sha256'] == filing
            and frozen['filing_period'] == sample['period_end'], 'fixed baseline binding mismatch')
    session = EvidencePack(pack['snapshot'], pack['documents'], pack['manifests'])
    section = pack['manifests'][0]['sections'][0]['locator']
    result = session.collect(SimpleNamespace(query=BASELINE_QUERY, document_sha256=filing, section=section))
    read = {item['ref']: item for item in session.view()}
    require(set(read) == {item['reference'] for item in frozen['read']}, 'fixed baseline read set changed')
    support = {item['reference'] for item in frozen['read'] if item['has_source_explanation'] is True}
    for item in frozen['read']:
        require(read[item['reference']]['page_number'] == item['page'], 'fixed baseline page changed')
    require(support == {filing + ':/page[4]/block[1]'}
            and '收款攻坚' in read[next(iter(support))]['source_text'], 'manually marked support is unavailable')
    return {'query': result['query'], 'counter_query': result['counter_query'], 'read_refs': sorted(read),
            'read_pages': reference_pages(read, read), 'opened_contexts': result['read_refs'],
            'gold_support_read_refs': sorted(support), 'cited_refs': [], 'answer': None,
            'aspect_labels': None, 'conservative_refusal': None, 'external_model_https_attempts': 0}


def canonical_report(report, archived_report=None):
    require(report.get('formal_report') is True and report.get('status') == 'published'
            and report.get('schema_version') == 'investigation-report.2'
            and report.get('investigation_status') in ('succeeded', 'unresolved'),
            'a formal downloaded R-03 investigation is required')
    body = {key: value for key, value in report.items() if key not in {'formal_report', 'published_at', 'investigation_status'}}
    body['status'] = report['investigation_status']
    h = sha256(canonical({key: value for key, value in body.items() if key != 'content_hash'})).hexdigest()
    require(body.get('content_hash') == h, 'published report content hash mismatch')
    if archived_report is not None:
        require(strict_json(archived_report) == body, 'archived report does not match published data')
        return sha256(archived_report).hexdigest()
    return sha256(canonical(body)).hexdigest()


def report_read_refs(ledger):
    opened = {sha + ':' + block for sha, block in ledger['read_ids']}
    rows = {row['document_sha256'] + ':' + block for row in ledger['log']
            if row['operation'] in ('read_context', 'read_section', 'get_table') and row['status'] in ('read', 'cache_hit')
            for block in row.get('block_ids', [])}
    require(opened == rows, 'report read references do not match its tool ledger')
    return opened


def verify_report(report, mode, sample, pack, seal, status=None, archived_report=None):
    report_hash = canonical_report(report, archived_report)
    identity, anchor, filing = report['identity'], report['report_anchor'], sample['filing']
    require(report['model_mode'] == mode == report['metadata']['model_mode'], 'report model mode mismatch')
    require(report['provenance']['source_mode'] == 'online' and identity == pack['identity']
            and anchor['question_id'] == QUESTION and anchor['report_period'] == sample['period_end']
            and anchor['parent_snapshot_hash'] == seal['snapshot_sha256'],
            'report parent, period, or source does not match the verified case')
    if status:
        require(status['report_ref'] == report_hash and status['status'] == 'succeeded'
                and status['run_id'] == report['metadata']['run_id']
                and status['parent_run_id'] == anchor['parent_run_id']
                and status['snapshot_ref'] == report['input_hash'] and status['source_mode'] == 'online'
                and status['model_sends_reserved'] == report['model_calls'],
                'report is not bound to the recorded run status')
    for field, amount in (('net_profit', 'net_profit_yuan'), ('operating_cash_flow', 'operating_cash_flow_yuan')):
        fact = report['cashflow_facts'][field]
        require(fact['value_decimal'] == sample[amount] and fact['currency'] == sample['currency']
                and fact['period_start'] == sample['period_start'] and fact['period_end'] == sample['period_end']
                and fact['state'] == 'available' and fact['unit'] == 'native_currency_unit',
                f'consolidated parent fact mismatch: {field}')
    scope, = report['source_scope']
    require(scope['document_sha256'] == filing['sha256'] and scope['official_url'] == filing['url']
            and scope['report_period'] == sample['period_end'], 'published scope source mismatch')
    blocks = {filing['sha256'] + ':' + block['block_id']: block for block in pack['documents'][0]['blocks']}
    reads = report_read_refs(report['tool_ledger'])
    require(reads <= set(blocks), 'report includes an unverified read block')
    refs = {ref for claim in report['claims'] for ref in claim['evidence_refs']}
    index = report['evidence_index']
    require(refs == set(index) <= reads, 'published proof includes an unread or unbound quotation')
    for ref, quotation in index.items():
        block = blocks[ref]
        require(quotation['official_url'] == filing['url'] and quotation['report_period'] == sample['period_end']
                and quotation['page_number'] == block['page_number'] and quotation['locator'] == block['block_id']
                and bool(quotation['source_text']) and quotation['source_text'] in block['source_text'],
                'published quotation does not match its frozen block')
    question, = report['questions']
    labels = question['coverage']
    require(question['question_id'] == QUESTION and set(labels) == set(ASPECTS)
            and all(type(labels[name]) is bool for name in ASPECTS), 'report question contract mismatch')
    causal = {name: {ref for claim in report['claims']
                     if claim['answered_aspect'] == name and claim['claim_type'] == 'company_explanation'
                     for ref in claim['evidence_refs']} for name in ASPECTS}
    expected = sample['pre_model_labels']
    review_targets = [{'claim_id': claim['claim_id'], 'aspect': claim['answered_aspect'],
                       'statement': claim['statement'], 'evidence_refs': claim['evidence_refs']}
                      for claim in report['claims']]
    return {'model_mode': mode, 'source_mode': 'online', 'source_provenance_verified': True, 'report_sha256': report_hash,
            'report_hash_basis': 'archived_report_bytes' if archived_report is not None else 'canonical_projection',
            'analysis_status': report['investigation_status'], 'coverage_reasons': question.get('coverage_reasons'),
            'answer': question['status'], 'matches_expected_answer': question['status'] == expected['answer'],
            'aspect_labels': labels, 'matches_expected_aspect': {name: labels[name] == expected[name] for name in ASPECTS},
            'conservative_refusal': not labels['profit_divergence'] and not causal['profit_divergence'],
            'read_refs': sorted(reads), 'read_pages': reference_pages(reads, blocks), 'cited_refs': sorted(refs),
            'cited_pages': reference_pages(refs, blocks), 'change_explanation_cited_refs': sorted(causal['cashflow_change']),
            'model_operations_in_report': report['model_calls'], 'human_review_targets': review_targets,
            'program_rejections': report.get('program_rejections'),
            'claim_semantics_human_review': None}


def recorded_bytes(directory, name, run_manifest):
    if directory is None:
        return None
    path = directory / name
    if not path.is_file():
        return None
    raw = path.read_bytes()
    if run_manifest:
        expected = run_manifest.get('artifact_sha256', {}).get(name)
        require(sha256(raw).hexdigest() == expected, f'run artifact hash mismatch: {name}')
    return raw


def recorded_artifact(directory, name, run_manifest):
    raw = recorded_bytes(directory, name, run_manifest)
    return strict_json(raw) if raw is not None else None


def archive_report(bundle):
    if bundle is None:
        return None
    try:
        with ZipFile(BytesIO(bundle)) as archive:
            require(sorted(archive.namelist()) == ['report.json', 'report.md'], 'invalid report archive entries')
            info = archive.getinfo('report.json')
            require(0 < info.file_size <= MAX_REPORT_BYTES, 'invalid archived report size')
            return archive.read(info)
    except (BadZipFile, RuntimeError) as exc:
        raise ValueError('invalid report archive') from exc


def compare(directory=None, explicit_report=None, manifest_path=None, registry=None):
    sample, pack, seal = sample_context(registry)
    baseline = fixed_retrieval(sample, pack)
    manifest_supplied = manifest_path is not None
    if directory is None and manifest_path is not None:
        directory = manifest_path.parent
    if directory is not None:
        require(directory.is_dir(), 'pilot run directory does not exist')
    manifest_path = manifest_path or (directory / 'manifest.json' if directory else None)
    run_manifest = json_file(manifest_path, optional=not manifest_supplied) if manifest_path else None
    if run_manifest:
        require(run_manifest.get('focus') == 'cashflow-pilot' and run_manifest.get('synthetic') is False,
                'manifest does not describe the verified real-input pilot')
    def load(name):
        return recorded_artifact(directory, name, run_manifest)

    if current := load('cashflow-input-manifest.json'):
        require(all(current.get(key) == seal[key] for key in seal), 'run input manifest changed from the frozen case')
    standalone = json_file(explicit_report) if explicit_report else None
    if standalone:
        require(standalone.get('model_mode') in ('mock', 'live'), 'explicit report has no supported model mode')
    runs = {}
    for mode in ('mock', 'live'):
        status = load(f'cashflow-{mode}-status.json')
        report = standalone if standalone and standalone['model_mode'] == mode else load(f'cashflow-{mode}-report.json')
        bundle = archive_report(recorded_bytes(directory, f'cashflow-{mode}-report.zip', run_manifest)) if report else None
        trace = load(f'cashflow-{mode}-trace.json')
        operation_counts = status.get('model_operations') if status else None
        if trace is not None:
            require(status and trace['run_id'] == status['run_id'] and trace['snapshot_hash'] == status['snapshot_ref']
                    and trace['model_sends_reserved'] == status['model_sends_reserved']
                    and trace['model_operations'] == operation_counts, 'retained trace is not bound to the recorded run')
        dispatch = load('cashflow-live-dispatch.json') if mode == 'live' else None
        attempts = dispatch['provider_https_attempts'] if dispatch else (0 if mode == 'mock' and status and run_manifest else None)
        if dispatch and run_manifest:
            require(attempts == run_manifest.get('external_model_calls'), 'HTTPS dispatch count differs from run manifest')
        if attempts is not None:
            require(type(attempts) is int and 0 <= attempts <= sample['external_model_attempt_limit'], 'invalid actual request count')
        verdict = verify_report(report, mode, sample, pack, seal, status, bundle) if report else None
        gold = set(baseline['gold_support_read_refs'])
        read = set(verdict['read_refs']) if verdict else set()
        cited = set(verdict['change_explanation_cited_refs']) if verdict else set()
        runs[mode] = {'terminal_status': status['status'] if status else None,
                      'terminal_error': (status.get('terminal_error') or None) if status else None,
                      'model_sends_reserved': status['model_sends_reserved'] if status else None,
                      'model_operation_counts': operation_counts,
                      'external_model_https_attempts': attempts,
                      'published_report': verdict,
                      'gold_support_read_refs': sorted(read & gold) if verdict else None,
                      'gold_support_cited_refs': sorted(cited & gold) if verdict else None,
                      'extra_cited_refs_vs_fixed_reads': sorted(cited - set(baseline['read_refs'])) if verdict else None}
    return {'schema_version': 'finrun-cashflow-pilot-comparison.1', 'case': sample['case'],
            'official_filing_sha256': sample['filing']['sha256'], 'pre_model_labels_sha256': sample['pre_model_labels']['sha256'],
            'baseline': baseline, 'runs': runs, 'human_efficiency': None, 'model_superiority': None,
            'evaluation_network_requests': 0}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run-dir', type=Path, help='optional isolated cashflow-pilot evidence directory')
    parser.add_argument('--report', type=Path, help='optional formal JSON report')
    parser.add_argument('--run-manifest', type=Path, help='optional cashflow pilot manifest')
    parser.add_argument('--registry', type=Path, help='optional matching frozen registry pack')
    parser.add_argument('--output', type=Path, help='write comparison JSON, otherwise print to stdout')
    args = parser.parse_args()
    try:
        encoded = json.dumps(compare(args.run_dir, args.report, args.run_manifest, args.registry), ensure_ascii=False, indent=2) + '\n'
        if args.output:
            with args.output.open('x', encoding='utf-8', newline='\n') as output:
                output.write(encoded)
        else:
            print(encoded, end='')
    except (OSError, ValueError, KeyError, TypeError) as exc:
        parser.error(str(exc))


if __name__ == '__main__':
    main()
