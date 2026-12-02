"""Real local TCP/API validation over previously fetched online cache versions."""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import time
import uuid

import httpx


def main() -> int:
    root=Path(__file__).resolve().parents[1]
    out=root/'artifacts/validation'/('d1-history-api-'+dt.datetime.now(dt.timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'-'+uuid.uuid4().hex[:6])
    out.mkdir(parents=True)
    token=secrets.token_urlsafe(36)
    env={**os.environ,'FINRUN_DATA_TOKEN':token,'PYTHONPATH':str(root/'python')}
    with socket.socket() as listener:
        listener.bind(('127.0.0.1',0));port=listener.getsockname()[1]
    process=subprocess.Popen([sys.executable,'-m','uvicorn','finrun_data.app:create_app','--factory','--host','127.0.0.1','--port',str(port),'--no-access-log'],
                             env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,cwd=root,
                             creationflags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0)
    checks=[]
    result={'result':'fail','checks':checks,'external_model_calls':0,'scope':'real TCP server, cached online data; no fresh source or model requests'}
    try:
        with httpx.Client(base_url=f'http://127.0.0.1:{port}',trust_env=False,timeout=15) as client:
            for _ in range(60):
                if process.poll() is not None:raise RuntimeError('owned server exited before readiness')
                try:
                    health=client.get('/healthz')
                    if health.status_code==200:break
                except httpx.HTTPError:pass
                time.sleep(0.1)
            else:raise RuntimeError('owned server readiness timeout')
            headers={'x-finrun-token':token,'x-finrun-instance':health.json()['instance_id']}
            for market,code in (('CN','600036'),('HK','00005'),('US','JPM')):
                op='tcp-'+uuid.uuid4().hex
                body={'operation_id':op,'kind':'history_bundle','payload':{'market':market,'code':code},'timeout_seconds':120}
                denied=client.post('/v1/operations',json=body)
                assert denied.status_code==401
                accepted=client.post('/v1/operations',headers=headers,json=body)
                assert accepted.status_code==202
                for _ in range(100):
                    view=client.get('/v1/operations/'+op,headers=headers).json()
                    if view['exit_confirmed']:break
                    time.sleep(0.1)
                else:raise RuntimeError('cached operation did not finish')
                assert view['status']=='completed',view.get('error')
                value=view['result']
                assert value['cache']['state']=='hit'
                assert value['cache']['requests_this_call']==0
                assert len(value['dataset']['display_periods'])==12
                assert len(value['dataset']['periods'])==20
                assert client.post('/v1/operations/'+op+'/ack',headers=headers,json={'receipt_sha256':view['receipt_sha256']}).status_code==200
                checks.append({'market':market,'code':code,'auth_denied':True,'completed':True,'cache_hit':True,'source_requests_this_call':0,'display_periods':12,'fetched_periods':20,'receipt_ack':True,'version':value['input_hash']})
            result['result']='pass'
    except Exception as exc:
        result['error_type']=type(exc).__name__
    finally:
        if process.poll() is None:
            process.terminate()
            try:process.wait(timeout=8)
            except subprocess.TimeoutExpired:process.kill();process.wait(timeout=5)
        result['owned_server_exited']=process.poll() is not None
        (out/'manifest.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
        print(json.dumps({'result':result['result'],'cases':len(checks),'owned_server_exited':result['owned_server_exited'],'evidence':str(out/'manifest.json'),'error_type':result.get('error_type')},ensure_ascii=False))
    return 0 if result['result']=='pass' else 2


if __name__=='__main__':
    raise SystemExit(main())
