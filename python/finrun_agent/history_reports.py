"""History report evidence is reconstructed by a network-disabled fixed tool."""
from __future__ import annotations
from decimal import Decimal
import json
import re
from finrun_tools.history_metrics import calculate,digest
from finrun_tools.history import supplemental as calculate_supplemental
from .reports import ReportValidationError

def fail(code):raise ReportValidationError(code,code)
def build_evidence(data,basics,supplemental=None,*,snapshot_id,input_hash):
    subjects={}
    for row in basics['periods']:
        for name,m in row['metrics'].items():
            val=m['value_decimal'];sid=row['period_end']+':'+name
            subjects[sid]={'subject_id':sid,'period_end':row['period_end'],'value_decimal':val,'unit':m['unit'],'currency':m['currency'],
                           'direction':'unknown' if val is None else 'positive' if Decimal(val)>0 else 'negative' if Decimal(val)<0 else 'zero',
                           'evidence_ids':[m['evidence_id']],'state':m['state'],'reason':m['reason']}
    for tool,result in (supplemental or {}).items():
        for name,m in result['metrics'].items():
            val=m['value_decimal'];sid=tool+'.'+name
            subjects[sid]={'subject_id':sid,'period_end':m['period_end'],'value_decimal':val,'unit':m['unit'],'currency':m['currency'],
                           'direction':'unknown' if val is None else 'positive' if Decimal(val)>0 else 'negative' if Decimal(val)<0 else 'zero',
                           'evidence_ids':[m['evidence_id']],'state':m['state'],'reason':m['reason']}
    return {'snapshot_id':snapshot_id,'input_hash':input_hash,'company':data['company'],'subjects':subjects,'hypothesis_options':{}}

def validate_claims(claims,evidence):
    if not isinstance(claims,dict) or set(claims)!={'snapshot_id','input_hash','observations','hypotheses'}:fail('CLAIMS_SCHEMA_INVALID')
    if claims['snapshot_id']!=evidence['snapshot_id'] or claims['input_hash']!=evidence['input_hash']:fail('CLAIMS_SNAPSHOT_MISMATCH')
    if not isinstance(claims['observations'],list) or not 1<=len(claims['observations'])<=12 or claims['hypotheses']!=[]:fail('CLAIMS_SCHEMA_INVALID')
    seen=set();result=[]
    for o in claims['observations']:
        if not isinstance(o,dict) or set(o)!={'subject_id','value_decimal','direction','evidence_ids'}:fail('CLAIMS_SCHEMA_INVALID')
        sid=o['subject_id']
        if not isinstance(sid,str) or sid in seen or sid not in evidence['subjects']:fail('CLAIM_SUBJECT_INVALID')
        s=evidence['subjects'][sid]
        if o['value_decimal']!=s['value_decimal']:fail('CLAIM_VALUE_MISMATCH')
        if o['direction']!=s['direction']:fail('CLAIM_DIRECTION_MISMATCH')
        if o['evidence_ids']!=s['evidence_ids']:fail('CLAIM_EVIDENCE_MISMATCH')
        seen.add(sid);result.append(dict(s))
    return result

def build_report(data,basics,supplemental,claims,metadata):
    if data['eligibility']['state']!='nonfinancial':fail('HISTORY_DISPLAY_ONLY')
    if basics!=calculate(data):fail('HISTORY_METRIC_TAMPER')
    if set(supplemental)-{'history_cashflow_analysis','history_debt_analysis'}:fail('HISTORY_TOOL_UNKNOWN')
    for name,result in supplemental.items():
        if result!=calculate_supplemental(data,name):fail('HISTORY_SUPPLEMENTAL_TAMPER')
    if metadata.get('workflow_version')!='finrun-history-agent.1.0' or metadata.get('prompt_version')!='history-claims.1.0' or metadata.get('model_mode') not in ('mock','live') or type(metadata.get('model_calls')) is not int or not 1<=metadata['model_calls']<=6:fail('REPORT_METADATA_INVALID')
    run=metadata.get('run_id');input_hash=digest(data)
    if not isinstance(run,str) or not re.fullmatch('[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}',run):fail('REPORT_METADATA_INVALID')
    evidence=build_evidence(data,basics,supplemental,snapshot_id=run,input_hash=input_hash);observations=validate_claims(claims,evidence)
    return {'schema_version':'history-report.1.0','formal_report':False,'status':'validated_candidate','input_hash':input_hash,
            'history_input_hash':data['history_input_hash'],'source_mode':'online','company':data['company'],'observed_at':data['observed_at'],
            'source_quality':data['source_quality'],'analysis_quality':basics['analysis_quality'],'quality':basics['analysis_quality'],
            'periods':basics['periods'],'rules':basics['rules'],'effective_hash':basics['effective_hash'],'signal_hash':basics['signal_hash'],
            'observations':observations,'supplemental':supplemental,'metadata':metadata,
            'evidence':{'subjects':evidence['subjects'],'fields':{p['plans'][key]['evidence_id']:{'field':key,'period_end':p['period_end'],'fact':fact,'context':p['plans'][key]} for p in data['periods'] for key,fact in p['fields'].items()}},
            'limitations':['Amounts retain native currency. Unknown values are never estimated.','TTM uses a verified prior complete FY plus current YTD minus the prior same-stage YTD.','Only the latest period generates current demo-rule signals.','Complete describes the declared calculation scope, not a financial audit.','Demo thresholds are not industry standards. No trading advice.']}

def safe(value):return str(value).replace('&','&amp;').replace('<','&lt;').replace('>','&gt;').replace('|','&#124;').replace('\r',' ').replace('\n',' ')
def render_markdown(report):
    c=report['company'];lines=['# '+safe(c['market']+' '+c['code']+' '+c['name']), '', '来源观察：'+safe(report['observed_at']),
    '模型模式：'+safe(report['metadata']['model_mode'])+'；来源质量：'+safe(report['source_quality'])+'；分析质量：'+safe(report['analysis_quality']),
    '输入版本：'+report['history_input_hash'],'','## 经校验的观察','']
    for o in report['observations']:lines.append('- '+safe(o['subject_id'])+'：'+safe(o['value_decimal'] if o['value_decimal'] is not None else 'unknown · '+str(o['reason']))+' '+safe(o['unit'])+'；证据 '+safe(','.join(o['evidence_ids'])))
    lines+=['','## 逐期指标与TTM','','| 期间 | 指标 | 原币数值或比率 | 状态 / 原因 |','| --- | --- | --- | --- |']
    for row in report['periods']:
        for name,m in row['metrics'].items():lines.append('| '+safe(row['period_end'])+' | '+safe(name)+' | '+safe(m['value_decimal'] if m['value_decimal'] is not None else 'unknown')+' | '+safe(m['state']+' '+str(m['reason'] or ''))+' |')
    lines+=['','## 最新期演示规则','']
    lines+=['- '+r['rule_id']+'：'+r['state']+'；'+safe(r['reason'] or '') for r in report['rules']]
    lines+=['','## 限制','']+['- '+safe(v) for v in report['limitations']]
    return '\n'.join(lines)+'\n'
