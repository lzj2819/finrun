"""Fixed history tool wire protocol, selected by registered Go entrypoint."""
from __future__ import annotations
import json
import re
import sys
from .history_metrics import Engine,calculate,canonical,digest,decimal_text,signal_projection

TOOLS=('history_observation','history_metrics','history_cashflow_analysis','history_debt_analysis','history_validate_report')
FIELDS=set(('revenue','parent_net_profit','net_profit','operating_cash_flow','operating_cost','total_assets','total_liabilities','monetary_funds','short_term_borrowings','long_term_borrowings','noncurrent_liabilities_due_one_year','current_assets','current_liabilities','accounts_receivable','inventory','capital_expenditure','total_equity'))
HASH=re.compile('[0-9a-f]{64}')
def strict_json(raw):
    def pairs(items):
        out={}
        for key,val in items:
            if key in out:raise ValueError('DUPLICATE_JSON_KEY')
            out[key]=val
        return out
    value=json.loads(raw,object_pairs_hook=pairs,parse_float=lambda _:(_ for _ in ()).throw(ValueError('FLOAT_FORBIDDEN')),parse_constant=lambda _:(_ for _ in ()).throw(ValueError('NONFINITE_FORBIDDEN')))
    if not isinstance(value,dict):raise ValueError('OBJECT_REQUIRED')
    return value

def validate_input(data):
    if data.get('schema_version')!='history-analysis.1.0' or not HASH.fullmatch(data.get('history_input_hash','')):raise ValueError('ANALYSIS_CONTRACT')
    if not 1<=len(data['display_periods'])<=12 or not 1<=len(data['periods'])<=20:raise ValueError('PERIOD_LIMIT')
    ends=[p['period_end'] for p in data['periods']]
    if len(ends)!=len(set(ends)) or ends!=sorted(ends,reverse=True) or data['display_periods']!=ends[:len(data['display_periods'])]:raise ValueError('PERIOD_ORDER')
    for p in data['periods']:
        if set(p['fields'])!=FIELDS or set(p['plans'])!=FIELDS:raise ValueError('FIELD_CONTRACT')
        for key,f in p['fields'].items():
            value=f['value_decimal']
            if value is not None and (not isinstance(value,str) or len(value)>100 or not re.fullmatch(r'-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?',value)):raise ValueError('DECIMAL_CONTRACT')
            plan=p['plans'][key]
            if plan['state'] not in ('verified','unknown') or not isinstance(plan['evidence_id'],str):raise ValueError('PLAN_CONTRACT')
    return data

def supplemental(data,name):
    engine=Engine(data);end=data['display_periods'][0]
    if name=='history_cashflow_analysis':
        ops=[engine.operand(end,f) for f in ('operating_cash_flow','net_profit')];reason=engine.compatible(ops)
        result=engine.result('cashflow_profit_gap',end,ops,reason,None if reason else decimal_text(ops[0]['value']-ops[1]['value']),unit='native_currency_unit')
        return {'schema_version':'history-supplemental.1.0','tool_name':name,'period_end':end,'metrics':{'cashflow_profit_gap':result},'limitations':['No free cash flow definition or new risk threshold is introduced.']}
    fields=('total_liabilities','short_term_borrowings','long_term_borrowings','noncurrent_liabilities_due_one_year','monetary_funds')
    values={}
    for field in fields:
        op=engine.operand(end,field);reason=None if op['state']=='available' else op['reason']
        values[field]=engine.result(field,end,[op],reason,None if reason else decimal_text(op['value']),unit='native_currency_unit')
    return {'schema_version':'history-supplemental.1.0','tool_name':name,'period_end':end,'metrics':values,'limitations':['Source debt categories are shown separately; unavailable balances are never replaced with zero.']}

def observation(data):
    if data['eligibility']['state']=='nonfinancial':return calculate(data)
    facts=[]
    for p in data['periods']:
        if p['period_end'] not in data['display_periods']:continue
        for field,f in p['fields'].items():facts.append({'period_end':p['period_end'],'field':field,'fact':{k:v for k,v in f.items() if k not in ('source_ref','source_label')},'context':{k:v for k,v in p['plans'][field].items() if k not in ('evidence_id','proof')}})
    projection={'schema_version':'history-effective.1.0','eligibility':data['eligibility']['state'],'company':{k:data['company'][k] for k in ('market','code','exchange','source_company_id')},'mapping_version':data['mapping_version'],'plan_version':data['plan_version'],'facts':sorted(facts,key=lambda x:(x['period_end'],x['field']))}
    signal=signal_projection(facts,data['mapping_version'],data['plan_version'])
    return {'schema_version':'history-observation.1.0','effective_hash':digest(projection),'signal_hash':digest(signal),'effective_projection':projection,'analysis_quality':'not_applicable','periods':[],'rules':[]}

def main():
    request=None;name=sys.argv[1] if len(sys.argv)==2 else ''
    try:
        if name not in TOOLS:raise ValueError('UNSUPPORTED_TOOL')
        raw=sys.stdin.buffer.readline((2<<20)+1)
        if len(raw)>2<<20 or not raw.endswith(b'\n'):raise ValueError('INPUT_FRAME_LIMIT')
        request=strict_json(raw);keys={'schema_version','tool_name','call_id','input_hash','analysis_input'}
        if name=='history_validate_report':keys.add('report_input')
        if set(request)!=keys or request['schema_version']!='history-tool.1.0' or request['tool_name']!=name or not re.fullmatch('[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}',request['call_id']):raise ValueError('TOOL_CONTRACT')
        data=validate_input(request['analysis_input'])
        if digest(data)!=request['input_hash']:raise ValueError('INPUT_HASH_MISMATCH')
        if name=='history_metrics':result=calculate(data)
        elif name=='history_observation':result=observation(data)
        elif name=='history_validate_report':
            from finrun_agent.history_reports import build_report,render_markdown
            report=build_report(data,**request['report_input']);result={'report':report,'markdown':render_markdown(report)}
        else:result=supplemental(data,name)
        response={k:request[k] for k in ('schema_version','tool_name','call_id','input_hash')};response.update(status='ok',result=result);code=0
    except Exception as exc:
        error=str(exc) if isinstance(exc,ValueError) and re.fullmatch('[A-Z][A-Z0-9_]{1,63}',str(exc)) else 'HISTORY_TOOL_INVALID'
        response={'schema_version':'history-tool.1.0','tool_name':name,'call_id':request.get('call_id','') if isinstance(request,dict) else '', 'input_hash':request.get('input_hash','') if isinstance(request,dict) else '', 'status':'error','error':{'code':error,'message':'History tool validation or calculation failed'}};code=2
    raw=canonical(response)+b'\n'
    if len(raw)>4<<20:sys.stderr.write('HISTORY_TOOL_OUTPUT_LIMIT\n');return 3
    sys.stdout.buffer.write(raw);sys.stdout.buffer.flush();return code
if __name__=='__main__':raise SystemExit(main())
