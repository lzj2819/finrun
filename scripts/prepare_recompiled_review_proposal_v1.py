"""Prepare an unsealed, non-executable review-only proposal from audited packets."""
import hashlib
import json
from decimal import Decimal
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'python'))
from finrun_agent.evidence_acceptance import fee
from finrun_agent.evidence_research_experimental import canonical,digest

PACKETS=ROOT/'artifacts/validation/recompiled-review-preparation-20261103-r3'
CASES=['AAPL-B_current_MDA','AAPL-C_current_MDA','MSFT-B_current_MDA','MSFT-C_current_MDA']

def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()

def main():
    packets=[json.loads((PACKETS/(name+'.json')).read_bytes()) for name in CASES]
    files={}
    for row in packets:
        if not row['measurement']['capacity_passed_locally']:raise ValueError('CAPACITY_FAILED')
        if row['inherited_ledger']['sends']!=2 or row['inherited_ledger']['active_seconds']>=600:raise ValueError('INVALID_PARENT_LEDGER')
        for source in row['source_files']:
            path=ROOT/source['path']
            if sha(path)!=source['sha256']:raise ValueError('PARENT_SOURCE_CHANGED')
            files[source['path']]=source['sha256']
        path=PACKETS/(row['run_id']+'.json');files[path.relative_to(ROOT).as_posix()]=sha(path)
    for path in [ROOT/'python/finrun_agent/recompiled_review_v1.py',ROOT/'scripts/recompiled_review_offline_mock_v1.py',ROOT/'scripts/audit_recompiled_review_packets.py',PACKETS/'independent-wire-audit.json',Path(__file__).resolve()]:
        files[path.relative_to(ROOT).as_posix()]=sha(path)
    peak=sum((fee(max(24000,len(bytes.fromhex(row['wire_hex']))+4096),4096) for row in packets),Decimal(0))
    if peak>Decimal('0.12'):raise ValueError('SCOPE_PEAK_EXCEEDED')
    proposal={'version':'recompiled-review-proposal.1','status':'unsealed_not_authorized_not_executable','scope_id':'evidence-recompiled-draft-review-20261103-r1',
      'allowance_usd':'0.12','max_new_sends':4,'per_case_sends':1,'max_case_sends_including_parent':6,'max_case_active_seconds_including_parent':600,
      'max_scope_reservation_usd':str(peak),'cases':[{'run_id':p['run_id'],'wire_sha256':p['wire_sha256'],'inherited_ledger':p['inherited_ledger'],'tokens':p['measurement']['offline_tokens'],'compilation_sha256':p['compilation_sha256']} for p in packets],
      'files':[{'path':k,'sha256':v} for k,v in sorted(files.items())], 'limitations':['reviewer-only, not full pipeline','mock-only runner; no live supervisor or authorization implementation','review output is not financial truth']}
    out=ROOT/'artifacts/validation/recompiled-review-proposal-20261103-r1';out.mkdir(parents=True,exist_ok=False)
    with (out/'proposal.json').open('xb') as stream:stream.write(canonical(proposal))
    print(json.dumps({'proposal_sha256':digest(proposal),'status':proposal['status'],'files':len(files),'peak_usd':str(peak)}))

if __name__=='__main__':main()
