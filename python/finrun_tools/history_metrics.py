"""Versioned Decimal calculations over Go-verified historical fiscal plans.

No source retrieval, year-end inference, quarter synthesis or FX conversion.
Unknown operands retain evidence and reasons; they never become zero.
"""
from __future__ import annotations
from decimal import Decimal, localcontext, ROUND_HALF_EVEN
import hashlib
import json

VERSION='history-metrics.1.0'
SIGNAL_SCHEMA='history-signal.1.0'
SIGNAL_FACT_KEYS=('value_decimal','missing_reason','currency','amount_unit','period_basis','period_start','period_end')
SIGNAL_PLAN_KEYS=('state','fiscal_year','stage','fiscal_start','fiscal_end','calendar','basis','definition','scope','standard')
FLOWS=('revenue','parent_net_profit','net_profit','operating_cash_flow','operating_cost')
RATIOS={'debt_ratio':('total_liabilities','total_assets'),
        'net_margin':('net_profit','revenue'),
        'cashflow_profit_coverage':('operating_cash_flow','net_profit'),
        'current_ratio':('current_assets','current_liabilities'),
        'gross_margin':('revenue','operating_cost'),
        'receivables_revenue':('accounts_receivable','revenue'),
        'inventory_assets':('inventory','total_assets')}

def canonical(value):
    return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False).encode('utf8')
def digest(value):return hashlib.sha256(canonical(value)).hexdigest()
def signal_projection(projected,mapping_version,plan_version):
    """Business-signal fingerprint over the same projected facts as the
    effective projection. Source field names, evidence ids, reasons and proofs
    are excluded: none of them can change a metric or rule outcome."""
    rows=[{'period_end':x['period_end'],'field':x['field'],
           'fact':{k:x['fact'][k] for k in SIGNAL_FACT_KEYS if k in x['fact']},
           'plan':{k:x['context'][k] for k in SIGNAL_PLAN_KEYS if k in x['context']}} for x in projected]
    return {'schema_version':SIGNAL_SCHEMA,'rules_version':'history-demo.1.0','mapping_version':mapping_version,
            'plan_version':plan_version,'facts':sorted(rows,key=lambda r:(r['period_end'],r['field']))}

def decimal_text(value):
    if value==0:return '0'
    return format(value,'f').rstrip('0').rstrip('.') if '.' in format(value,'f') else format(value,'f')
def division(a,b):
    with localcontext() as ctx:
        ctx.prec=220;ctx.rounding=ROUND_HALF_EVEN
        return decimal_text((a/b).quantize(Decimal('0.000000000001')))

class Engine:
    def __init__(self,data):
        if data.get('schema_version')!='history-analysis.1.0' or data.get('plan_version') not in ('source-fiscal-plan.1','source-fiscal-plan.2'):raise ValueError('HISTORY_ANALYSIS_VERSION')
        if len(data['periods'])>20 or len(data['display_periods'])>12:raise ValueError('HISTORY_PERIOD_LIMIT')
        self.data=data;self.periods={p['period_end']:p for p in data['periods']}
        if len(self.periods)!=len(data['periods']):raise ValueError('DUPLICATE_HISTORY_PERIOD')
        self.cache={}

    def operand(self,end,field):
        p=self.periods[end];f=p['fields'][field];plan=p['plans'][field]
        return {'end':end,'field':field,'fact':f,'plan':plan,'ids':[plan['evidence_id']],
                'state':'available' if f['value_decimal'] is not None and plan['state']=='verified' else 'unknown',
                'reason':plan.get('reason') or f.get('missing_reason') or 'field_context_unconfirmed',
                'value':None if f['value_decimal'] is None else Decimal(f['value_decimal'])}

    def compatible(self,ops,*,interval=True,years=False):
        if any(o['state']!='available' for o in ops):return 'missing_or_unverified_dependency'
        first=ops[0]
        for o in ops[1:]:
            for key in ('currency','amount_unit'):
                if not first['fact'].get(key) or first['fact'][key]!=o['fact'].get(key):return 'currency_or_unit_incomparable'
            for key in ('scope','standard','calendar'):
                if not first['plan'].get(key) or first['plan'][key]!=o['plan'].get(key):return 'scope_or_fiscal_regime_incomparable'
            if years and first['plan']['definition']!=o['plan']['definition']:return 'field_definition_incomparable'
        flows=[o for o in ops if o['plan']['basis']!='instant']
        if any(o['plan']['basis']!='year_to_date' for o in flows):return 'cumulative_period_unconfirmed'
        if interval and flows and any(o['fact']['period_start']!=flows[0]['fact']['period_start'] or o['end']!=flows[0]['end'] for o in flows):return 'flow_intervals_incomparable'
        if not years and len({o['end'] for o in ops})!=1:return 'different_period_end'
        return None

    def result(self,name,end,ops,reason=None,value=None,unit='ratio',**extra):
        ids=sorted({ref for o in ops for ref in o['ids']})
        result={'metric_id':name,'formula_id':VERSION+':'+name,'period_end':end,
                'state':'unknown' if reason else 'available','value_decimal':value,'unit':unit,
                'currency':ops[0]['fact'].get('currency') if ops else None,
                'dependencies':ids,'reason':reason,
                'intervals':[{'period_end':o['end'],'field':o['field'],'period_start':o['fact'].get('period_start'),
                              'basis':o['plan']['basis'],'fiscal_year':o['plan']['fiscal_year'],'stage':o['plan']['stage']} for o in ops],**extra}
        result['evidence_id']='metric:'+digest(result)
        return result

    def previous(self,o):
        plan=o['plan'];matches=[]
        for end,p in self.periods.items():
            other=p['plans'][o['field']]
            if other['fiscal_year']==plan['fiscal_year']-1 and other['stage']==plan['stage']:
                matches.append(end)
        return matches[0] if len(matches)==1 else None

    def yoy(self,end,field):
        current=self.operand(end,field);previous=self.previous(current);name=field+'_yoy'
        if previous is None:return self.result(name,end,[current],'same_stage_previous_fiscal_year_missing')
        old=self.operand(previous,field);ops=[current,old];reason=self.compatible(ops,interval=False,years=True)
        if reason:return self.result(name,end,ops,reason)
        a,b=current['value'],old['value'];delta=decimal_text(a-b)
        transition=('profit_to_loss' if b>0 and a<0 else 'loss_to_profit' if b<0 and a>0 else 'positive_to_zero' if b>0 and a==0 else 'other') if field in ('parent_net_profit','net_profit') else None
        if b<=0:return self.result(name,end,ops,'nonpositive_denominator',absolute_change=delta,profit_transition=transition)
        return self.result(name,end,ops,value=division(a-b,b),absolute_change=delta,profit_transition=transition)

    def ratio(self,end,name):
        fields=RATIOS[name];ops=[self.operand(end,f) for f in fields];reason=self.compatible(ops)
        if reason:return self.result(name,end,ops,reason)
        a,b=[o['value'] for o in ops]
        if name=='gross_margin':a,b=a-b,a
        if b<=0:return self.result(name,end,ops,'nonpositive_denominator')
        result=self.result(name,end,ops,value=division(a,b))
        if name=='receivables_revenue':result['note']='period_end_receivables_divided_by_actual_YTD_revenue_not_turnover_days'
        return result

    def ttm(self,end,field):
        key=(end,field)
        if key in self.cache:return self.cache[key]
        current=self.operand(end,field);ops=[current];name=field+'_ttm'
        if current['state']!='available' or current['plan']['basis']!='year_to_date':
            out=self.result(name,end,ops,'current_cumulative_period_unconfirmed',unit='native_currency_unit')
        elif current['plan']['stage']=='FY':
            out=self.result(name,end,ops,value=decimal_text(current['value']),unit='native_currency_unit',method='complete_fiscal_year')
        else:
            old_end=self.previous(current);annual=[]
            for other,p in self.periods.items():
                pl=p['plans'][field]
                if pl['fiscal_year']==current['plan']['fiscal_year']-1 and pl['stage']=='FY':annual.append(other)
            if old_end is None or len(annual)!=1:
                out=self.result(name,end,ops,'TTM_dependencies_missing_within_20_periods',unit='native_currency_unit')
            else:
                fy=self.operand(annual[0],field);old=self.operand(old_end,field);ops=[fy,current,old]
                reason=self.compatible(ops,interval=False,years=True)
                if not reason and (fy['plan']['stage']!='FY' or fy['plan']['fiscal_start']!=old['plan']['fiscal_start'] or fy['plan']['fiscal_end']!=fy['end']):reason='previous_complete_FY_unconfirmed'
                if not reason:
                    from datetime import date,timedelta
                    if date.fromisoformat(fy['end'])+timedelta(days=1)!=date.fromisoformat(current['plan']['fiscal_start']):reason='fiscal_boundary_discontinuity'
                out=self.result(name,end,ops,reason, None if reason else decimal_text(fy['value']+current['value']-old['value']),unit='native_currency_unit',method='previous_FY_plus_current_YTD_minus_previous_same_stage_YTD')
        self.cache[key]=out;return out

    def ttm_yoy(self,end,field):
        current=self.ttm(end,field);o=self.operand(end,field);previous=self.previous(o);name=field+'_ttm_yoy'
        if previous is None:return self.result(name,end,[o],'previous_same_stage_TTM_missing')
        old=self.ttm(previous,field);ops=[self.operand(end,field),self.operand(previous,field)]
        reason=self.compatible(ops,interval=False,years=True)
        if not reason and (current['state']!='available' or old['state']!='available'):reason='TTM_dependency_unknown'
        result=self.result(name,end,ops,reason)
        result['dependencies']=sorted(set(current['dependencies']+old['dependencies']))
        if not reason:
            a,b=Decimal(current['value_decimal']),Decimal(old['value_decimal']);result['absolute_change']=decimal_text(a-b)
            if field in ('parent_net_profit','net_profit'):result['profit_transition']='profit_to_loss' if b>0 and a<0 else 'loss_to_profit' if b<0 and a>0 else 'other'
            if b<=0:result.update(state='unknown',reason='nonpositive_denominator')
            else:result['value_decimal']=division(a-b,b)
        result.pop('evidence_id',None);result['evidence_id']='metric:'+digest(result);return result

    def rules(self,end,metrics):
        o=lambda field:self.operand(end,field)
        output=[]
        for rule in ('R-01','R-02','R-03','R-04'):
            fields={'R-01':['revenue'],'R-02':['parent_net_profit'],'R-03':['net_profit','operating_cash_flow'],'R-04':['total_liabilities','total_assets']}[rule]
            ops=[o(f) for f in fields];dependencies=[];reason=None;trigger=None
            if rule in ('R-01','R-02','R-04'):
                metric=metrics[{'R-01':'revenue_yoy','R-02':'parent_net_profit_yoy','R-04':'debt_ratio'}[rule]];dependencies=metric['dependencies'];reason=metric['reason']
                if metric['state']=='available':trigger=Decimal(metric['value_decimal'])<=Decimal('-0.1') if rule=='R-01' else Decimal(metric['value_decimal'])<=Decimal('-0.2') if rule=='R-02' else Decimal(metric['value_decimal'])>=Decimal('0.7')
                if rule=='R-02' and metric.get('profit_transition')=='profit_to_loss':trigger=True;reason=None
            else:
                reason=self.compatible(ops);dependencies=[i for op in ops for i in op['ids']]
                if not reason:trigger=ops[0]['value']>0 and ops[1]['value']<0
            domain=[{'field':op['field'],'definition':op['plan']['definition'],'currency':op['fact'].get('currency'),'unit':op['fact']['amount_unit'],'stage':op['plan']['stage'],'basis':op['plan']['basis'],'calendar':op['plan']['calendar'],'scope':op['plan']['scope'],'standard':op['plan']['standard']} for op in ops]
            output.append({'rule_id':rule,'rule_version':'history-demo.1.0','period_end':end,'state':'unknown' if trigger is None else 'triggered' if trigger else 'not_triggered','reason':reason,'dependencies':sorted(set(dependencies)),'comparison_domain':digest(domain),'domain':domain})
        return output

    def calculate(self):
        rows=[]
        with localcontext() as ctx:
            ctx.prec=220
            for end in self.data['display_periods']:
                metrics={f+'_yoy':self.yoy(end,f) for f in ('revenue','parent_net_profit','operating_cash_flow')}
                metrics.update({name:self.ratio(end,name) for name in RATIOS})
                for field in FLOWS:
                    metrics[field+'_ttm']=self.ttm(end,field);metrics[field+'_ttm_yoy']=self.ttm_yoy(end,field)
                rows.append({'period_end':end,'metrics':metrics})
        rules=self.rules(rows[0]['period_end'],rows[0]['metrics'])
        used=sorted({ref for row in rows for m in row['metrics'].values() for ref in m['dependencies']})
        # V1 includes all displayed 17 fields and only actually used older facts.
        projected=[]
        for end,p in self.periods.items():
            for field,fact in p['fields'].items():
                plan=p['plans'][field]
                if end not in self.data['display_periods'] and plan['evidence_id'] not in used:continue
                projected.append({'period_end':end,'field':field,'fact':{k:v for k,v in fact.items() if k not in ('source_ref','source_label')},
                                  'context':{k:v for k,v in plan.items() if k not in ('evidence_id','proof')}})
        projection={'schema_version':'history-effective.1.0','company':{k:self.data['company'][k] for k in ('market','code','exchange','source_company_id')},'mapping_version':self.data['mapping_version'],'plan_version':self.data['plan_version'],'facts':sorted(projected,key=lambda x:(x['period_end'],x['field']))}
        signal=signal_projection(projected,self.data['mapping_version'],self.data['plan_version'])
        return {'schema_version':VERSION,'history_input_hash':self.data['history_input_hash'],'periods':rows,'rules':rules,'analysis_quality':'partial' if any(m['state']=='unknown' for row in rows for m in row['metrics'].values()) else 'complete','effective_projection':projection,'effective_hash':digest(projection),'signal_hash':digest(signal)}

def calculate(data):return Engine(data).calculate()
