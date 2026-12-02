import copy
from pathlib import Path
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'python'))
from test_history_metrics import golden
from finrun_tools.history_metrics import calculate,digest
from finrun_agent.history_reports import build_evidence,build_report,validate_claims
from finrun_agent.reports import ReportValidationError

def inputs():
    data=golden();data.update(eligibility={'state':'nonfinancial'},observed_at='2026-10-20T00:00:00Z',source_quality='partial');data['company']['name']='Controlled fixture'
    basics=calculate(data);metadata={'run_id':'h-controlled','model':'controlled','model_mode':'mock','model_calls':2,'generated_at':'2026-10-20T00:01:00Z','workflow_version':'finrun-history-agent.1.0','prompt_version':'history-claims.1.0','tool_decisions':[]}
    e=build_evidence(data,basics,snapshot_id=metadata['run_id'],input_hash=digest(data));sid=next(iter(e['subjects']));s=e['subjects'][sid]
    claims={'snapshot_id':metadata['run_id'],'input_hash':digest(data),'observations':[{'subject_id':sid,**{k:s[k] for k in ('value_decimal','direction','evidence_ids')}}],'hypotheses':[]}
    return data,basics,claims,metadata,e

class HistoryReportTests(unittest.TestCase):
    def test_checked_report_preserves_declared_12_period_scope(self):
        d,b,c,m,e=inputs();r=build_report(d,b,{},c,m);self.assertEqual(r['schema_version'],'history-report.1.0');self.assertEqual(len(r['periods']),12);self.assertFalse(r['formal_report']);self.assertEqual(len(r['evidence']['fields']),340)
    def test_claim_amount_period_identity_and_references_are_not_model_authority(self):
        d,b,c,m,e=inputs()
        for key,value in [('value_decimal','999'),('direction','unknown'),('evidence_ids',['invented'])]:
            bad=copy.deepcopy(c);bad['observations'][0][key]=value
            with self.subTest(key=key),self.assertRaises(ReportValidationError):validate_claims(bad,e)
        for key,value in [('snapshot_id','other-owner-run'),('input_hash','c'*64)]:
            bad=copy.deepcopy(c);bad[key]=value
            with self.assertRaises(ReportValidationError):validate_claims(bad,e)
        bad=copy.deepcopy(c);bad['observations'][0]['unit']='USD'
        with self.assertRaises(ReportValidationError):validate_claims(bad,e)
    def test_metrics_replayed_and_financial_or_unknown_is_display_only(self):
        d,b,c,m,e=inputs();bad=copy.deepcopy(b);bad['periods'][0]['metrics']['revenue_ttm']['value_decimal']='999'
        with self.assertRaises(ReportValidationError):build_report(d,bad,{},c,m)
        for state in ('financial','unconfirmed'):
            d,b,c,m,e=inputs();d['eligibility']['state']=state
            with self.assertRaises(ReportValidationError):build_report(d,b,{},c,m)
    def test_unknown_claim_cannot_be_filled(self):
        d,b,c,m,e=inputs();d['periods'][0]['fields']['net_profit']['value_decimal']=None;b=calculate(d);e=build_evidence(d,b,snapshot_id=m['run_id'],input_hash=digest(d));sid=d['display_periods'][0]+':net_margin';s=e['subjects'][sid];c={'snapshot_id':m['run_id'],'input_hash':digest(d),'observations':[{'subject_id':sid,**{k:s[k] for k in ('value_decimal','direction','evidence_ids')}}],'hypotheses':[]};validate_claims(c,e);c['observations'][0]['value_decimal']='0'
        with self.assertRaises(ReportValidationError):validate_claims(c,e)
