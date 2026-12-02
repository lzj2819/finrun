"""Generate offline semantic candidates, retaining independently reconstructable originals."""
import hashlib
import json
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'python'))
from finrun_agent.evidence_semantic_projection import project_evidence
from finrun_data.sec_retrieval_v4 import item_number

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / 'artifacts/validation/financial-evidence-stages234-20261101-r4'
SOURCE = ROOT / 'artifacts/validation/financial-evidence-stage5-preparation-20261102-r1/comparison-pack-r7'
OUT = ROOT / 'artifacts/validation/financial-evidence-semantic-20261102-r3'

def canonical(x):
    return json.dumps(x, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode('utf8')
def sha(x): return hashlib.sha256(x).hexdigest()
def read(path): return json.loads(path.read_text(encoding='utf8'))
def write(path, obj):
    with path.open('xb') as f: f.write(canonical(obj) + b'\n')

def main():
    OUT.mkdir(exist_ok=False)
    summary = {}
    for ticker in ('AAPL', 'MSFT'):
        target = OUT / ticker
        target.mkdir()
        run = BASE / (ticker + '-run')
        manifest = read(run / 'manifest.json')
        supplied = read(SOURCE / ticker / 'evidence_supply.json')['B']['sections']
        records = []
        for i, doc in enumerate(manifest['documents']):
            idxpath = run / 'assets' / ('index-%d.json' % i)
            ib = idxpath.read_bytes(); idx = json.loads(ib)
            raw = (ROOT / doc['raw_path']).read_bytes()
            assert sha(ib) == manifest['indices'][i]['sha256']
            assert sha(raw) == doc['raw_sha256'] == idx['document_sha256']
            text = raw.decode(idx['encoding'])
            for item in ('7', '8'):
                sections = [s for s in idx['sections'] if item_number(s['heading']) == item]
                assert sections
                for n, section in enumerate(sections):
                    name = ticker + '/sections/' + doc['accession'] + '-item' + item + '-candidate' + str(n) + '.html'
                    start, end = section['source_start'], section['source_end']
                    assert 0 <= start < end <= len(text)
                    previous = (SOURCE / name).read_bytes()
                    assert text[start:end].encode('utf8') == previous
                    matched = next(s for s in supplied if s['file'] == name)
                    assert section == matched['section']
                    assert [b for b in idx['blocks'] if b['source_start'] < end and b['source_end'] > start] == matched['blocks']
                    records.append({'file': name, 'item': item, 'document_sha256': sha(raw), 'index_sha256': sha(ib), 'source_start': start, 'source_end': end, 'section_sha256': sha(previous), 'heading': section['heading'], 'connection': 'unknown', 'reason': 'physical range replayed; logical relation to repeated headings or continuation requires independent verification'})
        write(target / 'sections_replay.json', {'ranges': records, 'logical_completeness': 'unknown', 'rule': 'all indexed Item 7 and 8 ranges, in index order; no inferred joins', 'explicit_continuation': 'unknown; physical ranges alone do not establish connection'})
        summary[ticker] = {}
        for arm in ('B','C'):
            path = SOURCE / ticker / (arm + '_candidate.json')
            source = read(path)
            audit = target / (arm + '_audit_original.json')
            write(audit, source['evidence'])
            projected = project_evidence(source['evidence'])
            assert project_evidence(read(audit)) == projected
            candidate = dict(source, evidence=projected, representation='semantic-projection.1', semantic_projection_version='1', audit_sha256=sha(audit.read_bytes()), source_candidate_sha256=sha(path.read_bytes()))
            write(target / (arm + '_candidate.json'), candidate)
            size = len(canonical(candidate))
            summary[ticker][arm] = {'source_sha256': sha(path.read_bytes()), 'audit_sha256': sha(audit.read_bytes()), 'projection_sha256': sha(canonical(projected)), 'candidate_sha256': sha((target / (arm + '_candidate.json')).read_bytes()), 'bytes': size, 'limit_bytes': 524288, 'capacity': 'blocked_byte_limit' if size > 524288 else 'token_capacity_unknown', 'audit_reprojection_equal': True, 'truncated': False}
        write(target / 'capacity.json', summary[ticker])
    write(OUT / 'manifest.json', {'version': 'semantic-projection.1', 'results': summary, 'strict_pair_ready': False, 'logical_completeness': 'unknown', 'live_execution_allowed': False})
    print(json.dumps(summary, indent=2))
if __name__ == '__main__': main()
