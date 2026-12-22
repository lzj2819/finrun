"""Formal reader3: all frozen markets, complete accepted content and legacy exports."""
from archive_support import require_archive
import asyncio
from copy import deepcopy
import io
import json
from pathlib import Path
import sys
import unittest
import zipfile
ROOT=Path(__file__).resolve().parents[2]
sys.path[:0]=[str(ROOT/'python'),str(ROOT/'scripts')]
from build_research28_fixtures import build
from finrun_agent.research_v28.reader_v3 import build_reader,build_projection,narrative
from finrun_agent.research_v28.reading import validate_reading
from finrun_agent.research_v28.markdown import reading_markdown,bundle
from finrun_agent.research_v28.rendering import render_statement
from finrun_agent.research_validation import document_hash
from finrun_agent.model import AgentError

class Reader3Tests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  cls.cases={(m,o):asyncio.run(build(m,optional=o,reading_version='research-reading.3.0')) for m in ('CN','HK','US') for o in (False,True)}
 def test_complete_accepted_content_locatable_with_or_without_optional_questions(self):
  for (m,o),result in self.cases.items():
   report=result[6]['report'];r=report['reading'];p=r['reader']
   validate_reading(report,r,semantics=self._semantics(result))
   self.assertEqual(set(p['block_locations']),{b['block_id'] for b in r['blocks']})
   self.assertEqual({e['fact_id'] for e in p['evidence']},set(r['evidence_index']))
   claims={c['claim_id']:c for c in p['claims']}
   self.assertEqual(len(claims),len(p['claims']))
   self.assertEqual(set(claims),{c['claim_id'] for kind,c in narrative(p) if kind=='claim'})
   for b in r['blocks']:
    c=claims[p['block_locations'][b['block_id']]]
    self.assertIn(b['block_id'],c['block_ids']);self.assertTrue(set(b['source_statement_ids'])<=set(c['source_statement_ids']))
   if not o:self.assertEqual(p['historical'],[]);self.assertFalse(any(b['predicate'].startswith(('growth_','cashflow_')) for b in r['blocks']))
 @staticmethod
 def _semantics(result):
  from finrun_agent.research_v28.semantics import semantic_catalog
  session=result[0];findings=result[3]
  sem=semantic_catalog(session._data,[f['metric_ref'] for f in findings.facts])
  fields={row['plans'][name]['evidence_id']:value for row in session._data.analysis_input['periods'] for name,value in row['fields'].items()}
  for item in sem.values():
   for dep,context in item['source_contexts'].items():context.update({k:fields[dep][k] for k in ('source_field','source_ref','source_label','value_decimal') if k in fields[dep]})
  return sem
 def test_reader3_schema_matches_actual_tree(self):
  import jsonschema
  schema=json.loads((ROOT/'contracts/schemas/research-reader3.schema.json').read_text(encoding='utf8'))
  for result in self.cases.values():jsonschema.validate(result[6]['report']['reading'],schema)
 def test_parent_publication_and_tamper(self):
  result=self.cases['US',True];r=deepcopy(result[6]['report']);reading=r['reading'];sem=self._semantics(result)
  r.update(formal_report=True,status='published',published_at='2026-10-26T00:00:00Z')
  self.assertEqual(build_reader(r,semantics=sem),reading)
  for target in ('fact','content','parent','review'):
   q=deepcopy(r)
   if target=='fact':q['research']['analyst']['facts'][0]['value_decimal']='999'
   elif target=='content':q['reading']['reader']['claims'][0]['text']='经营原因：猜测'
   elif target=='parent':q['company']['name']='changed'
   else:q['research']['reviewer']['decisions'][0]['decision']='reject'
   with self.assertRaises((AgentError,ValueError)):validate_reading(q,q['reading'],semantics=sem)
 def test_exports_share_complete_narrative_and_exact_assets(self):
  for result in self.cases.values():
   report=result[6]['report'];r=report['reading'];md=result[6]['markdown']
   self.assertEqual(md,reading_markdown(report,r));self.assertEqual(bundle(report),bundle(report))
   for c in r['reader']['claims']:
    from finrun_agent.research_v28.reader import escape_reader_text
    self.assertIn(escape_reader_text(c['text']),md)
    for anchor in c['evidence_anchors']:self.assertIn('](#'+anchor+')',md)
   with zipfile.ZipFile(io.BytesIO(bundle(report))) as z:
    self.assertEqual(z.read('report.md').decode(),md)
    self.assertEqual(set(z.namelist()),{'report.md',*(c['mobile_asset_name'] for c in r['charts'])})
 def test_every_legal_fallback_predicate_and_unknown_predicate_fail_closed(self):
  report=deepcopy(self.cases['CN',False][6]['report']);old=report['reading']
  # Rendering-unit variants retain accepted IDs, isolating the projection boundary;
  # they are not claimed to be new compiler/model reports.
  for pred in ('formula_definition','comparison_unavailable','relation_unavailable','value_available','value_positive','value_negative','value_zero','missing_dependency'):
   variant=deepcopy(old);b=variant['blocks'][0];b['predicate']=pred
   b['text']='已批准的确定性边界表达。'
   projection=build_projection(report,variant)
   self.assertIn(b['block_id'],projection['block_locations'])
  variant=deepcopy(old);variant['blocks'][0]['predicate']='invented_predicate'
  with self.assertRaises(AgentError):build_projection(report,variant)
 def test_missing_period_context_is_not_guessed(self):
  report=deepcopy(self.cases['US',True][6]['report']);old=report['reading']
  for e in old['evidence_index'].values():e['source_contexts']={};e['intervals']=[]
  p=build_projection(report,old)
  gross=next(e for e in p['evidence'] if e['label']=='毛利率')
  self.assertIn('口径以保存字段为准',gross['period']);self.assertNotIn('01-01',gross['period'])
 def test_no_claim_from_unreviewed_table_values(self):
  report=deepcopy(self.cases['CN',False][6]['report'])
  report['research']['analyst']['statements']=[];report['research']['analyst']['question_results']=[]
  r=build_reader(report)
  # Restated claims must be empty when no statement is accepted. The 对照层
  # position claims (ADR-0032) remain: they restate no statement and derive
  # solely from the metrics engine's verified per-period series.
  self.assertEqual([c for c in r['reader']['claims'] if c['location']!='position_context'],[])
  self.assertTrue(all(c['source_statement_ids']==[] and c['block_ids']==[] for c in r['reader']['claims']))
  self.assertEqual(r['charts'],[])
 def test_old_reader_versions_and_sidecar_stay_exact(self):
  require_archive(ROOT / 'artifacts/validation/report-b28-offline-20261025T104531Z')
  paths=[ROOT/'artifacts/validation/report-b28-offline-20261025T104531Z/reports-final-format/CN-report.json',ROOT/'artifacts/validation/agent-a28-reader-recovery-live-20261026T031812Z-68d41c/CN-report.json']
  for path in paths:
   r=json.loads(path.read_text(encoding='utf8'));self.assertEqual(reading_markdown(r,r['reading']),path.with_suffix('.md' if 'reports-final-format' in str(path) else '.markdown').read_text(encoding='utf8'))
  from finrun_agent.reading_v3 import build_projection as sidecar
  r=json.loads(paths[1].read_text(encoding='utf8'));self.assertEqual(sidecar(r)['schema_version'],'research-reading.3.0')

 def test_actual_noncalendar_fiscal_dates_and_partial_context(self):
  from finrun_agent.research_v28.reader_v3 import confirmed_span
  report=self.cases['US',True][6]['report'];p=report['reading']['reader']
  self.assertEqual(p['period'],'2026-06-27')
  gross=next(e for e in p['evidence'] if e['label']=='毛利率')
  self.assertIn('2025-09-28至2026-06-27',gross['period'])
  self.assertIsNone(confirmed_span([{'period_start':'2025-09-28','period_end':'2026-06-27','basis':'year_to_date','stage':'Q3'},{}],cumulative=True))
 def test_actual_compilation_negative_zero_relations_and_unknown(self):
  from test_research_reader_v2 import ReaderV2Tests
  from finrun_agent.research_v28.reader import escape_reader_text
  helper=ReaderV2Tests()
  for amount in (-500,-100,50,100,200):
   source=helper.synthetic_input(revenue=amount,cashflow=amount)
   result=asyncio.run(build(data=source,reading_version='research-reading.3.0'))[6]
   r=result['report'];reading=r['reading'];p=reading['reader']
   for e in p['evidence']:
    fact=next(f for f in r['research']['analyst']['facts'] if f['fact_id']==e['fact_id'])
    self.assertEqual(e['raw_value'],fact['value_decimal'])
   f=next(f for f in r['research']['analyst']['facts'] if f['metric_ref']=='2026-06-30:revenue_ttm')
   from finrun_agent.research_v28.formatting import format_fact
   self.assertIn(escape_reader_text(format_fact(f)['text']),result['markdown'])
   self.assertIn('模拟模型报告',p['report_info']);self.assertIn(escape_reader_text(p['report_info']),result['markdown'])
   self.assertEqual(r['research']['reviewer']['status'],'pass')
 def test_planner_group_example_compiles_and_five_groups_still_reject(self):
  from finrun_agent.research_v28.profile import controlled_plan
  from finrun_agent.research_v28.validation import compile_plan
  from finrun_agent.research_v28.feedback import ContractError
  session=self.cases['HK',False][0];selection=controlled_plan(session,optional=False)
  self.assertEqual(len(compile_plan(selection,session).selection.tool_choices),1)
  selection['tool_choices']=[{'intent_id':'five_'+str(i),'question_ids':[q['question_id']],'tool':'financial_context'} for i,q in enumerate(selection['questions'])]
  with self.assertRaises(ContractError) as error:compile_plan(selection,session)
  self.assertEqual(error.exception.code,'RESEARCH_NODE_SCHEMA')
  self.assertEqual(error.exception.validation_report['issues'][0]['path'],'/tool_choices')
  self.assertEqual(error.exception.validation_report['issues'][0]['maximum'],4)
if __name__=='__main__':unittest.main()

