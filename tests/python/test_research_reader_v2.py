"""Reader 2.0 selection, immutable legacy, binding and portable exports."""
import asyncio
import copy
import io
import json
from pathlib import Path
import sys
import unittest
import zipfile
from decimal import Decimal

ROOT=Path(__file__).resolve().parents[2]
sys.path[:0]=[str(ROOT/'python'),str(ROOT/'scripts')]
from build_research28_fixtures import build, FROZEN
from finrun_agent.model import AgentError
from finrun_agent.research_v28.reader import build_reader, validate_reader, escape_reader_text
from finrun_agent.research_v28.reading import build_reading
from finrun_agent.research_v28.markdown import reading_markdown, bundle
from finrun_agent.research_v28.formatting import format_fact


class ReaderV2Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.old={m:asyncio.run(build(m))[6]['report'] for m in ('CN','HK','US')}
        cls.new={}
        for m,r in cls.old.items():
            r=copy.deepcopy(r);r['reading']=build_reader(r);cls.new[m]=r

    def test_complete_evidence_and_omission_ledger_preserved(self):
        for m,r in self.new.items():
            old=build_reading(self.old[m]);new=r['reading']
            for key in ('blocks','evidence_index','coverage_map','question_results','coverage','verification_groups'):
                self.assertEqual(old[key],new[key])
            log=new['reader']['selection_log']
            self.assertEqual({x['block_id'] for x in log},{x['block_id'] for x in old['blocks']})
            self.assertTrue(any(not x['selected'] for x in log))
            accepted={d['target_id'] for d in r['research']['reviewer']['decisions'] if d['decision']=='accept'}
            for s in new['reader']['sections']:self.assertTrue(set(s['source_statement_ids'])<=accepted)

    def test_reader2_schema_matches_actual_tree(self):
        import jsonschema
        schema=json.loads((ROOT/'contracts/schemas/research-reader.schema.json').read_text(encoding='utf8'))
        for r in self.new.values():
            jsonschema.validate(r['reading'],schema)

    def test_rebuild_binds_full_parent(self):
        for r in self.new.values():
            validate_reader(r,r['reading'])
            changed=copy.deepcopy(r['reading']);changed['reader']['opening']='未经审查的原因'
            with self.assertRaises(AgentError):validate_reader(r,changed)
            changed=copy.deepcopy(r);changed['company']['name']='另一家公司'
            with self.assertRaises(AgentError):validate_reader(changed,r['reading'])

    def test_markdown_bundle_only_reader_text_and_necessary_images(self):
        for r in self.new.values():
            reading=r['reading'];md=reading_markdown(r,reading)
            for word in ('```','coverage','unknown','semantic_hash','完整逐期','原子结论','审计绑定','| ---'):
                self.assertNotIn(word,md)
            self.assertLess(len(md),1400)
            for section in reading['reader']['sections']:
                self.assertIn(escape_reader_text(section['summary']),md)
                for p in section['paragraphs']:self.assertIn(escape_reader_text(p),md)
            raw=bundle(r)
            self.assertEqual(raw,bundle(r))
            with zipfile.ZipFile(io.BytesIO(raw)) as z:
                self.assertEqual(z.read('report.md').decode(),md)
                self.assertEqual(set(z.namelist()),{'report.md',*(c['mobile_asset_name'] for c in reading['charts'])})

    def test_no_analysis_never_becomes_missing_financial_data(self):
        r=copy.deepcopy(self.old['CN']);r['research']['analyst']['statements']=[]
        r['research']['analyst']['question_results']=[]
        r['reading']=build_reader(r)
        self.assertEqual(r['reading']['reader']['sections'],[])
        self.assertEqual(r['reading']['charts'],[])
        self.assertNotIn('缺失',reading_markdown(r,r['reading']))

    def test_unapproved_statement_cannot_enter_projection(self):
        r=copy.deepcopy(self.old['CN']);r['research']['reviewer']['decisions'][0]['decision']='repair'
        with self.assertRaises(AgentError):build_reader(r)

    def test_us_parent_profit_does_not_replace_consolidated_and_missing_reason_stays_exact(self):
        md=reading_markdown(self.new['US'],self.new['US']['reading'])
        self.assertIn('合并净利润暂不能确认',md)
        self.assertIn('累计关系暂不能判断（所需的同期现金流或合并利润数据未能确认）',md)
        self.assertNotIn('期间尚未确认。',md)
        for c in self.new['HK']['reading']['charts']:
            if c['rows'][0]['currency']:self.assertEqual(c['rows'][0]['currency'],'CNY')

    def test_synthetic_format_only_negative_zero_tiny_values_keep_sign(self):
        for number,expected in [('-1','-'),('0','0.00'),('0.00000000001','+<'),('-0.00000000001','-<')]:
            r=copy.deepcopy(self.old['CN'])
            f=next(f for f in r['research']['analyst']['facts'] if f['metric_ref'].endswith(':revenue_ttm') and f['period_end']=='2026-06-30')
            f['value_decimal']=number
            reading=build_reader(r)
            text=reading_markdown(r,reading)
            self.assertIn(escape_reader_text(format_fact(f)['text']),text)
            self.assertTrue(format_fact(f)['display_value'].startswith(expected))

    def test_both_chart_layouts_use_identical_points_dates_and_approved_edges(self):
        for r in self.new.values():
            for c in r['reading']['charts']:
                for svg in (c['svg'],c['mobile_svg']):
                    self.assertNotIn('精确原值',svg);self.assertNotIn('同源表格',svg)
                    for row in c['rows']:self.assertIn(row['period_end']+' · '+row['text'],svg)
                self.assertEqual('<polyline' in c['mobile_svg'],c['kind']=='line')
                self.assertIn(c['rows'][0]['display_unit'],c['mobile_svg'])

    def test_legacy_bundle_and_reading_version_remain_unchanged(self):
        r=self.old['CN'];self.assertEqual(r['reading']['schema_version'],'research-reading.1.0')
        with zipfile.ZipFile(io.BytesIO(bundle(r))) as z:self.assertIn('report.json',z.namelist())

    def synthetic_input(self, revenue=100, parent=100, cashflow=100, consolidated=100):
        """Synthetic field values go through actual tools/catalog/compiler/mock review.

        These are NOT supplier data or a live quality evaluation.
        """
        data=json.loads((FROZEN/'CN.json').read_text(encoding='utf-8-sig'))
        data['company']['name']='Synthetic reader boundary fixture'
        for period in data['periods']:
            day=period['period_end'];year=int(day[:4]);stage={3:1,6:2,9:3,12:4}[int(day[5:7])]
            for name,amount in [('revenue',revenue),('parent_net_profit',parent),('operating_cash_flow',cashflow),('net_profit',consolidated)]:
                field=period['fields'][name]
                field.update(value_decimal=str((amount if year==2026 else 100)*stage),missing_reason=None,source_label='explicit synthetic boundary fixture',source_ref='d'*64)
        return data

    def test_nine_r1_directions_use_actual_catalog_compilation_and_mock_review(self):
        words={'positive':'增长','negative':'下降','zero':'持平'}
        for revenue,rs in [(200,'positive'),(100,'zero'),(50,'negative')]:
            for profit,ps in [(200,'positive'),(100,'zero'),(50,'negative')]:
                result=asyncio.run(build(data=self.synthetic_input(revenue,profit),reading_version='research-reading.2.0'))[6]
                r=result['report'];predicates={s['predicate'] for s in r['research']['analyst']['statements']}
                self.assertIn('growth_'+rs+'_'+ps,predicates)
                opening=r['reading']['reader']['opening']
                for sign in (rs,ps):self.assertIn(words[sign],opening)
                self.assertEqual(r['research']['reviewer']['status'],'pass')

    def test_three_r2_relations_and_confirmed_actual_dates_via_compiler(self):
        for amount,predicate,word in [(200,'cashflow_above_profit','高于'),(100,'cashflow_equal_profit','等于'),(50,'cashflow_below_profit','低于')]:
            result=asyncio.run(build(data=self.synthetic_input(cashflow=amount),reading_version='research-reading.2.0'))[6]
            r=result['report'];self.assertIn(predicate,{s['predicate'] for s in r['research']['analyst']['statements']})
            section=next(s for s in r['reading']['reader']['sections'] if s['topic']=='cashflow_quality')
            self.assertIn('最近12个月',section['summary'])
            self.assertIn('2026-01-01至2026-06-30累计经营净现金流'+word,section['paragraphs'][0])

    def test_missing_r1_does_not_create_a_new_growth_relationship(self):
        r=copy.deepcopy(self.old['CN'])
        r['research']['analyst']['statements']=[s for s in r['research']['analyst']['statements'] if not s['predicate'].startswith('growth_')]
        reading=build_reader(r)
        self.assertNotIn('收入与归母',reading['reader']['opening'])
        self.assertNotIn('增长',reading['reader']['opening'])

    def test_selection_ledger_accounts_for_every_displayed_chart_point_and_edge(self):
        for r in self.new.values():
            reading=r['reading'];log={x['block_id']:x for x in reading['reader']['selection_log']}
            blocks={sid:b for b in reading['blocks'] for sid in b['source_statement_ids']}
            for c in reading['charts']:
                for row in c['rows']:
                    for sid in row['source_statement_ids']:self.assertIn('chart_point',log[blocks[sid]['block_id']]['channels'])
                for sid in c['edge_statement_ids']:self.assertIn('chart_edge',log[blocks[sid]['block_id']]['channels'])
            for item in log.values():self.assertEqual(item['selected'],bool(item['channels']))

    def test_external_company_text_is_plain_markdown_text(self):
        r=copy.deepcopy(self.old['CN']);r['company']['name']='<script>x</script>\n# ![image](https://bad.invalid) **x**'
        r['reading']=build_reader(r);md=reading_markdown(r,r['reading'])
        self.assertNotIn('<script>',md);self.assertNotIn('\n# ![image]',md)
        self.assertIn('\\!\\[image\\]\\(https://bad.invalid\\)',md)

    def test_compiled_negative_zero_tiny_amounts_and_nonpositive_denominator(self):
        for amount in (Decimal('-500'),Decimal('-100'),Decimal('-99.9999999999')):
            result=asyncio.run(build(data=self.synthetic_input(revenue=amount),reading_version='research-reading.2.0'))[6]
            r=result['report'];f=next(f for f in r['research']['analyst']['facts'] if f['metric_ref']=='2026-06-30:revenue_ttm')
            self.assertIn(escape_reader_text(format_fact(f)['text']),result['markdown'])
            self.assertEqual(r['research']['reviewer']['status'],'pass')
        data=self.synthetic_input()
        data['periods'][0]['fields']['current_liabilities']['value_decimal']='0'
        result=asyncio.run(build(data=data,reading_version='research-reading.2.0'))[6]
        self.assertIn('分母不为正，无法按现有定义计算',result['markdown'])
        self.assertNotIn('unknown',result['markdown'])


if __name__=='__main__':unittest.main()
