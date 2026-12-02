import copy
import datetime as dt
from pathlib import Path
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'python'))
from finrun_tools.history_metrics import calculate,FLOWS

FIELDS=(*FLOWS,'total_assets','total_liabilities','monetary_funds','short_term_borrowings','long_term_borrowings','noncurrent_liabilities_due_one_year','current_assets','current_liabilities','accounts_receivable','inventory','capital_expenditure','total_equity')
FLOW=(*FLOWS,'capital_expenditure')
def golden():
    periods=[]
    ends=['2026-06-30','2026-03-31','2025-12-31','2025-09-30','2025-06-30','2025-03-31','2024-12-31','2024-09-30','2024-06-30','2024-03-31','2023-12-31','2023-09-30','2023-06-30','2023-03-31','2022-12-31','2022-09-30','2022-06-30','2022-03-31','2021-12-31','2021-09-30']
    for end in ends:
        year=int(end[:4]);stage={'03-31':'Q1','06-30':'H1','09-30':'Q3','12-31':'FY'}[end[5:]]
        fields={};plans={}
        for field in FIELDS:
            fields[field]={'value_decimal':'10','missing_reason':None,'currency':'CNY','amount_unit':'native_currency_unit','period_basis':'duration' if field in FLOW else 'instant','period_start':str(year)+'-01-01' if field in FLOW else None,'period_end':end,'source_field':field,'source_ref':'a'*64,'source_label':field}
            plans[field]={'evidence_id':'field:'+end+':'+field,'state':'verified','fiscal_year':year,'stage':stage,'fiscal_start':str(year)+'-01-01','fiscal_end':str(year)+'-12-31','calendar':'calendar:12-31','basis':'year_to_date' if field in FLOW else 'instant','definition':field,'scope':'consolidated','standard':'controlled','proof':['a'*64]}
        periods.append({'period_end':end,'report_type':stage,'fields':fields,'plans':plans})
    data={'schema_version':'history-analysis.1.0','plan_version':'source-fiscal-plan.1','mapping_version':'sdk-native-seventeen.1','company':{'market':'CN','code':'600000','exchange':'SH','source_company_id':'controlled'},'history_input_hash':'b'*64,'display_periods':ends[:12],'periods':periods}
    numbers={'2026-06-30':{'revenue':60,'parent_net_profit':4,'net_profit':10,'operating_cash_flow':-5,'operating_cost':36,'total_assets':200,'total_liabilities':150,'current_assets':100,'current_liabilities':50,'accounts_receivable':12,'inventory':20},
             '2025-12-31':dict(zip(FLOWS,[100,20,25,30,55])),
             '2025-06-30':dict(zip(FLOWS,[40,8,5,15,20])),
             '2024-12-31':{'revenue':80},'2024-06-30':{'revenue':30}}
    for period in periods:
        for field,value in numbers.get(period['period_end'],{}).items():period['fields'][field]['value_decimal']=str(value)
    return data

class HistoryMetricTests(unittest.TestCase):
    def test_independent_hand_worked_ten_metrics_and_five_TTM(self):
        out=calculate(golden());self.assertEqual(len(out['periods']),12);m=out['periods'][0]['metrics'];self.assertEqual(len(m),20)
        expected={'revenue_yoy':'0.5','parent_net_profit_yoy':'-0.5','operating_cash_flow_yoy':'-1.333333333333','debt_ratio':'0.75','net_margin':'0.166666666667','cashflow_profit_coverage':'-0.5','current_ratio':'2','gross_margin':'0.4','receivables_revenue':'0.2','inventory_assets':'0.1','revenue_ttm':'120','parent_net_profit_ttm':'16','net_profit_ttm':'30','operating_cash_flow_ttm':'10','operating_cost_ttm':'71','revenue_ttm_yoy':'0.333333333333'}
        for key,value in expected.items():self.assertEqual(m[key]['value_decimal'],value,key)
        self.assertEqual([r['state'] for r in out['rules']],['not_triggered','triggered','triggered','triggered'])
        self.assertEqual(m['revenue_ttm']['method'],'previous_FY_plus_current_YTD_minus_previous_same_stage_YTD')
        self.assertEqual(len(m['revenue_ttm']['dependencies']),3)

    def test_no_rolling_sum_no_fake_quarters_and_no_extra_dependency_fetch(self):
        data=golden();data['periods']=[p for p in data['periods'] if p['plans']['revenue']['stage'] in ('H1','FY')];data['display_periods']=[p['period_end'] for p in data['periods'][:6]]
        out=calculate(data);self.assertEqual(out['periods'][0]['metrics']['revenue_ttm']['value_decimal'],'120');self.assertEqual(len(out['periods']),6)
        data['periods']=[p for p in data['periods'] if p['period_end']!='2025-12-31'];data['display_periods']=[p['period_end'] for p in data['periods'][:6]];out=calculate(data);self.assertEqual(out['periods'][0]['metrics']['revenue_ttm']['state'],'unknown')

    def test_currency_scope_definition_and_unknown_never_substitute(self):
        for change in ('currency','scope','definition','state'):
            data=golden();p=data['periods'][4]
            if change=='currency':p['fields']['revenue']['currency']='USD'
            else:p['plans']['revenue'][change]={'scope':'parent_only','definition':'different_tag','state':'unknown'}[change]
            m=calculate(data)['periods'][0]['metrics'];self.assertEqual(m['revenue_yoy']['state'],'unknown');self.assertEqual(m['revenue_ttm']['state'],'unknown')
        data=golden();data['periods'][0]['fields']['net_profit']['value_decimal']=None;data['periods'][0]['fields']['net_profit']['missing_reason']='absent';out=calculate(data)
        self.assertEqual(out['rules'][2]['state'],'unknown');self.assertEqual(out['rules'][3]['state'],'triggered');self.assertEqual(out['analysis_quality'],'partial')

    def test_zero_negative_denominator_and_profit_transition(self):
        for old in ('0','-8'):
            data=golden();data['periods'][4]['fields']['parent_net_profit']['value_decimal']=old
            m=calculate(data)['periods'][0]['metrics']['parent_net_profit_yoy'];self.assertEqual(m['state'],'unknown');self.assertIsNotNone(m['absolute_change'])
        data=golden();data['periods'][0]['fields']['parent_net_profit']['value_decimal']='-4';out=calculate(data);m=out['periods'][0]['metrics']['parent_net_profit_yoy'];self.assertEqual(m['profit_transition'],'profit_to_loss');self.assertEqual(out['rules'][1]['state'],'triggered')
        data=golden();data['periods'][0]['fields']['current_liabilities']['value_decimal']='0';self.assertEqual(calculate(data)['periods'][0]['metrics']['current_ratio']['state'],'unknown')

    def test_projection_excludes_observation_source_hash_but_includes_actual_dependencies(self):
        data=golden();before=calculate(data)['effective_hash'];changed=copy.deepcopy(data);changed['history_input_hash']='c'*64
        for p in changed['periods']:
            for f in p['fields'].values():f['source_ref']='c'*64
            for f in p['plans'].values():f['proof']=['c'*64]
        self.assertEqual(calculate(changed)['effective_hash'],before)
        changed=copy.deepcopy(data);changed['periods'][-1]['fields']['total_assets']['value_decimal']='999';self.assertEqual(calculate(changed)['effective_hash'],before)
        changed=copy.deepcopy(data);changed['periods'][2]['fields']['revenue']['value_decimal']='101';self.assertNotEqual(calculate(changed)['effective_hash'],before)

    def test_single_quarter_or_changed_fiscal_regime_is_not_YTD(self):
        data=golden();data['periods'][0]['plans']['revenue']['basis']='single_quarter';m=calculate(data)['periods'][0]['metrics'];self.assertEqual(m['revenue_ttm']['state'],'unknown');self.assertEqual(m['revenue_yoy']['state'],'unknown')
        data=golden();data['periods'][0]['plans']['revenue']['calendar']='calendar:06-30';self.assertEqual(calculate(data)['periods'][0]['metrics']['revenue_ttm']['state'],'unknown')

    def test_actual_52_53_week_boundaries_not_calendar_year_subtraction(self):
        data=golden();mapping={'2026-06-30':('2026-06-27','2025-09-28','pending',2026,'Q3'),'2025-12-31':('2025-09-27','2024-09-29','2025-09-27',2025,'FY'),'2025-06-30':('2025-06-28','2024-09-29','pending',2025,'Q3'),'2024-12-31':('2024-09-28','2023-10-01','2024-09-28',2024,'FY'),'2024-06-30':('2024-06-29','2023-10-01','pending',2024,'Q3')}
        selected=[]
        for p in data['periods']:
            if p['period_end'] not in mapping:continue
            end,start,fyend,year,stage=mapping[p['period_end']];p['period_end']=end
            for field,plan in p['plans'].items():
                plan.update(fiscal_year=year,stage=stage,fiscal_start=start,fiscal_end=fyend,calendar='weeks:6');p['fields'][field]['period_end']=end
                if field in FLOW:p['fields'][field]['period_start']=start
            selected.append(p)
        data['periods']=selected;data['display_periods']=[selected[0]['period_end']]
        self.assertEqual(calculate(data)['periods'][0]['metrics']['revenue_ttm']['value_decimal'],'120')
