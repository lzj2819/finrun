"""Protocol-15 默认关闭 workflow 的离线合同、暂停恢复与固定 effect 测试。"""
from __future__ import annotations

import asyncio
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'python'))

from langgraph.checkpoint.memory import InMemorySaver
from finrun_agent.history_workflow import AttemptContext, WorkflowPaused, digest
from finrun_agent.investigation import InvestigationError
from finrun_agent.investigation_v1 import PROMPT_VERSION, WORKFLOW_VERSION
from finrun_agent.investigation_v1.__main__ import MockModel
from finrun_agent.investigation_v1.effects import candidate, execute, pack_for, projection
from finrun_agent.investigation_v1.workflow import build_graph, run_workflow
from finrun_agent.model import AgentError, PauseRequested, canonical
from finrun_agent.research_validation import document_hash
from finrun_data.sec_evidence_v4 import parse_document


def fixture():
    raw = (b'<html><body><h1>Item 7 Discussion</h1>'
           b'<p>Revenue increased as enterprise demand improved.</p>'
           b'<p>However, customer concentration remains a risk.</p>'
           b'<p>Management attributed the change to enterprise demand.</p></body></html>')
    document = parse_document(raw, hashlib.sha256(raw).hexdigest())
    manifest = {'document_sha256': document['document_sha256'], 'company': 'Synthetic Co',
                'market': 'US', 'code': 'SYNTH', 'source_company_id': 'controlled-synthetic',
                'report_period': '2026-06-30', 'parser_version': document['parser_version'],
                'source': {'provenance': 'online', 'official_url': 'https://example.invalid/filing'},
                'sections': [{'locator': 'Item 7', 'heading': 'Discussion'}]}
    snapshot = {'schema_version': 'history-analysis.1.0', 'company': {'name': 'Synthetic Co', 'market': 'US',
                'code': 'SYNTH', 'source_company_id': 'controlled-synthetic'},
                'periods': [{'period_end': '2026-06-30', 'metrics': {'revenue_ttm': {
                    'state': 'unknown', 'value_decimal': None, 'reason': 'controlled_unknown'}}}],
                'display_periods': ['2026-06-30']}
    return {'schema_version': 'investigation-canary-input.1', 'snapshot': snapshot,
            'documents': [document], 'manifests': [manifest],
            'identity': {'market': 'US', 'code': 'SYNTH', 'company': 'Synthetic Co',
                         'exchange': 'TEST', 'source_company_id': 'controlled-synthetic'},
            'provenance': {'source_mode': 'online', 'source_registry': [
                {'kind': 'official_filing', 'url': 'https://example.invalid/filing'}]}}


class Port:
    """用同一固定 effect 模拟 Go operation 账本；不是生产权限测试。"""
    def __init__(self, value=None, pause_step=None):
        self.value = value or fixture()
        self.pause_step = pause_step
        self.operations = {}
        self.nodes = {}
        self.retrievals = {}
        self.models = {}
        self.model_order = []
        self.reports = 0
        self.report = None
        self.drop_finish = False

    def effect(self, name, data):
        request = {'schema_version': 'investigation-effect.1', 'tool_name': name,
                   'call_id': 'controlled.' + name, 'input_hash': document_hash(self.value),
                   'analysis_input': self.value, 'report_input': data}
        return execute(name, request)['result']

    async def call(self, action, payload):
        if action == 'permit':
            if payload['step_id'] == self.pause_step:
                self.pause_step = None
                raise PauseRequested()
            return {'step_id': payload['step_id'], 'step_token': 'controlled-permit'}
        step = payload['step_id']
        if action == 'fetch':
            value = self.effect('investigation_validate_input', {})
            return {'snapshot_id': 'h-controlled', 'snapshot_hash': value['input_hash'], 'input_projection': value}
        if action == 'model_begin':
            if step in self.models:
                row = self.models[step]
                return {'operation_id': step, 'dispatch': False, 'response': row['response'], 'model_ref': row['ref']}
            self.models[step] = {'operation_id': step, 'response': None, 'ref': None, 'input_hash': payload['input_hash']}
            self.model_order.append(step)
            return {'operation_id': step, 'dispatch': True, 'response': None, 'model_ref': None}
        if action == 'model_finish':
            if self.drop_finish:
                self.drop_finish = False
                raise AgentError('CONTROL_TRANSPORT_UNKNOWN')
            row = self.models[payload['operation_id']]
            if row['response'] is not None:
                raise AssertionError('duplicate model finish')
            row['response'] = payload['response']
            row['ref'] = document_hash(payload['response'])
            return {'model_ref': row['ref'], 'response': row['response']}
        if action == 'model_error':
            return {}
        if action == 'tool':
            if payload['operation'] == 'retrieve':
                plan = self.nodes[payload['plan_ref']]['document']
                analyst = self.nodes[payload['analyst_ref']]['document']['response'] if 'analyst_ref' in payload else None
                previous = self.retrievals[payload['previous_ref']] if 'previous_ref' in payload else None
                result = self.effect('investigation_retrieve', {'plan': plan, 'analyst': analyst, 'previous': previous})
            else:
                node = payload['node']
                data = {'node': node, 'response': self.models[payload['model_step']]['response'],
                        'provenance': {'node': node, 'model_step': payload['model_step'],
                                       'model_ref': self.models[payload['model_step']]['ref']}}
                if node == 'analyst':
                    data.update(plan=self.nodes[payload['plan_ref']]['document'],
                                retrieval=self.retrievals[payload['retrieval_ref']],
                                correction_state=payload['correction_state'])
                elif node == 'reviewer':
                    data.update(claims=self.nodes[payload['analyst_ref']]['document']['claims'],
                                retrieval=self.retrievals[payload['retrieval_ref']])
                result = self.effect('investigation_validate_node', data)
            ref = document_hash(result)
            if payload['operation'] == 'accept':
                self.nodes[ref] = result
            if payload['operation'] == 'retrieve':
                self.retrievals[ref] = result
            return {'tool_ref': ref, 'result': result}
        if action == 'propose':
            if self.reports:
                raise AssertionError('duplicate publication')
            refs = payload['node_refs']
            retrieval_ref = payload['retrieval_refs']['i_retrieval_2' if 'i_retrieval_2' in payload['retrieval_refs'] else 'i_retrieval_1']
            steps = [{'step': step, 'request_hash': self.models[step]['input_hash'],
                      'response_hash': self.models[step]['ref']} for step in self.model_order]
            metadata = {'run_id': 'h-controlled', 'input_hash': document_hash(self.value),
                        'workflow_version': WORKFLOW_VERSION, 'prompt_version': PROMPT_VERSION,
                        'model_mode': 'mock', 'model': 'controlled', 'model_calls': len(steps),
                        'model_steps': steps, 'node_refs': refs, 'retrieval_refs': payload['retrieval_refs']}
            result = self.effect('investigation_validate_candidate', {
                'plan': self.nodes[refs['planner']]['document'],
                'claims': self.nodes[refs['analyst']]['document']['claims'],
                'decisions': self.nodes[refs['reviewer']]['document']['decisions'] if 'reviewer' in refs else [],
                'retrieval': self.retrievals[retrieval_ref], 'metadata': metadata,
                'revision_budget_exhausted': payload['revision_budget_exhausted']})
            self.reports += 1
            self.report = result['report']
            return {'accepted': True, 'report_ref': document_hash(result['report']), 'markdown_ref': digest(result['markdown'])}
        raise AssertionError(action)


async def run_once(port, model=None, saver=None):
    return await run_workflow(build_graph(saver or InMemorySaver()),
                              AttemptContext(port, model or MockModel('controlled')), 'h-controlled')


class FollowupModel(MockModel):
    def __init__(self, always_search=False):
        super().__init__('controlled')
        self.analyst_calls = 0
        self.always_search = always_search

    async def complete(self, request):
        data = json.loads(request['messages'][1]['content'].split('INPUT_DATA\n', 1)[1].split('\nOUTPUT_SCHEMA\n', 1)[0])
        if data['node'] == 'analyst':
            self.analyst_calls += 1
            if self.analyst_calls == 1 or self.always_search:
                question = data['questions'][0]
                value = {'schema_version': 'investigation-analysis.1', 'input_hash': data['input_hash'],
                         'action': 'search_more', 'claims': [], 'search': {
                             'question_id': question['question_id'], 'query': 'customer concentration',
                             'section': question['section']}}
                return {'model': self.model, 'message': {'role': 'assistant', 'content': canonical(value).decode('utf-8')},
                        'finish_reason': 'stop', 'usage': None}
        return await super().complete(request)


class RevisionModel(MockModel):
    def __init__(self):
        super().__init__('controlled')
        self.analyst_calls = 0
        self.reviewer_calls = 0

    async def complete(self, request):
        response = await super().complete(request)
        data = json.loads(request['messages'][1]['content'].split('INPUT_DATA\n', 1)[1].split('\nOUTPUT_SCHEMA\n', 1)[0])
        value = json.loads(response['message']['content'])
        if data['node'] == 'analyst':
            self.analyst_calls += 1
            if self.analyst_calls == 2:
                value['claims'][0]['statement'] = '公司管理层披露了经营变化，并保留公告原文所列适用范围。'
                response['message']['content'] = canonical(value).decode('utf-8')
        elif data['node'] == 'reviewer':
            self.reviewer_calls += 1
            if self.reviewer_calls == 1:
                for row in value['decisions']:
                    row.update(decision='revise', reason_code='unsupported_or_incomplete')
                response['message']['content'] = canonical(value).decode('utf-8')
        return response


class InvestigationV1Tests(unittest.TestCase):
    def test_normal_mock_run_is_fully_bound(self):
        port = Port()
        state = asyncio.run(run_once(port))
        self.assertEqual(state['phase'], 'done')
        self.assertEqual(state['model_calls'], 3)
        self.assertEqual(port.reports, 1)
        self.assertEqual(port.report['schema_version'], 'investigation-report.1')
        self.assertEqual(port.report['input_hash'], document_hash(port.value))
        self.assertEqual(port.report['workflow_version'], WORKFLOW_VERSION)
        self.assertTrue(port.report['claims'][0]['evidence_refs'])

    def test_every_normal_step_pauses_and_resumes_without_duplicate_effects(self):
        steps = ['i_fetch', 'i_planner_1', 'i_accept_planner_1', 'i_retrieval_1',
                 'i_analyst_1', 'i_accept_analyst_1', 'i_reviewer_1', 'i_accept_reviewer_1', 'publisher']
        for step in steps:
            with self.subTest(step=step):
                port, saver = Port(pause_step=step), InMemorySaver()
                with self.assertRaises(WorkflowPaused):
                    asyncio.run(run_once(port, saver=saver))
                reports = port.reports
                models = len(port.model_order)
                state = asyncio.run(run_once(port, model=MockModel('controlled'), saver=saver))
                self.assertEqual(state['phase'], 'done')
                self.assertEqual(port.reports, reports + 1)
                self.assertEqual(len(port.model_order), models + (3 - models))
                self.assertEqual(len(port.model_order), len(set(port.model_order)))

    def test_fixed_effect_rejects_identity_provenance_and_document_tampering(self):
        for mutate, code in [
            (lambda value: value['identity'].update(company='Other'), 'INVESTIGATION_IDENTITY_MISMATCH'),
            (lambda value: value['provenance'].update(source_mode='mixed'), 'INVESTIGATION_PROVENANCE_INVALID'),
            (lambda value: value['manifests'][0].update(report_period='2025-01-01'), 'INVESTIGATION_PERIOD_MISMATCH'),
            (lambda value: value['documents'][0]['blocks'][0].update(source_text='tampered'), 'EVIDENCE_PACK_INVALID'),
        ]:
            value = fixture()
            mutate(value)
            with self.subTest(code=code), self.assertRaises(InvestigationError) as caught:
                pack_for(value)
            self.assertEqual(caught.exception.code, code)

    def test_older_comparison_document_is_allowed_but_all_period_mismatch_fails(self):
        value = fixture()
        raw = b'<h1>Item 7 Prior</h1><p>Management described prior year demand.</p>'
        document = parse_document(raw, hashlib.sha256(raw).hexdigest())
        manifest = deepcopy(value['manifests'][0])
        manifest.update(document_sha256=document['document_sha256'], report_period='2025-06-30',
                        parser_version=document['parser_version'])
        value['documents'].append(document)
        value['manifests'].append(manifest)
        self.assertEqual(projection(value)['input_hash'], document_hash(value))
        value['manifests'][0]['report_period'] = '2024-06-30'
        with self.assertRaises(InvestigationError) as caught:
            projection(value)
        self.assertEqual(caught.exception.code, 'INVESTIGATION_PERIOD_MISMATCH')

    def test_source_registry_cannot_contain_credentials_or_response_bodies(self):
        value = fixture()
        value['provenance']['source_registry'][0]['headers'] = {'Authorization': 'forbidden'}
        with self.assertRaises(InvestigationError) as caught:
            projection(value)
        self.assertEqual(caught.exception.code, 'INVESTIGATION_SOURCE_REGISTRY_FORBIDDEN')
        value = fixture()
        value['provenance']['source_registry'][0]['public_locators'] = [{'nested': [{'access_token': 'forbidden'}]}]
        with self.assertRaises(InvestigationError) as caught:
            projection(value)
        self.assertEqual(caught.exception.code, 'INVESTIGATION_SOURCE_REGISTRY_FORBIDDEN')

    def test_unknown_financial_values_remain_unknown(self):
        value = fixture()
        result = projection(value)
        metric = result['snapshot']['periods'][0]['metrics']['revenue_ttm']
        self.assertEqual(metric['state'], 'unknown')
        self.assertIsNone(metric['value_decimal'])

    def test_one_followup_and_one_revision_fit_five_send_budget(self):
        followup = Port()
        state = asyncio.run(run_once(followup, FollowupModel()))
        self.assertEqual(state['model_calls'], 4)
        self.assertEqual(set(state['retrieval_refs']), {'i_retrieval_1', 'i_retrieval_2'})
        self.assertEqual(followup.reports, 1)
        revision = Port()
        state = asyncio.run(run_once(revision, RevisionModel()))
        self.assertEqual(state['model_calls'], 5)
        self.assertTrue(state['revision_used'])
        self.assertEqual(revision.reports, 1)

    def test_second_followup_is_rejected_without_another_reviewer(self):
        port = Port()
        with self.assertRaises(InvestigationError) as caught:
            asyncio.run(run_once(port, FollowupModel(always_search=True)))
        self.assertEqual(caught.exception.code, 'FOLLOWUP_SEARCH_INVALID')
        self.assertEqual(port.model_order, ['i_planner_1', 'i_analyst_1', 'i_analyst_2'])
        self.assertEqual(port.reports, 0)

    def test_unrecorded_model_result_cannot_be_resent_on_resume(self):
        class TrackingModel(MockModel):
            def __init__(self):
                super().__init__('controlled')
                self.calls = 0
            async def complete(self, request):
                self.calls += 1
                return await super().complete(request)
        port, saver, model = Port(), InMemorySaver(), TrackingModel()
        port.drop_finish = True
        with self.assertRaises(AgentError):
            asyncio.run(run_once(port, model, saver))
        self.assertEqual(model.calls, 1)
        with self.assertRaises(AgentError):
            asyncio.run(run_once(port, model, saver))
        self.assertEqual(model.calls, 1)
        self.assertEqual(port.reports, 0)

    def test_live_input_adapter_requires_explicit_identity_and_normalizes_geometry(self):
        value = fixture()
        old = {'schema_version': 'investigation-live-input.1', 'source_provenance': 'sample',
               'snapshot': value['snapshot'], 'documents': value['documents'], 'manifests': value['manifests']}
        old['snapshot']['company'] = {'name': 'Synthetic Co'}
        for manifest in old['manifests']:
            manifest['source']['provenance'] = 'sample'
            for key in ('market', 'code', 'source_company_id'):
                manifest.pop(key, None)
            manifest['layout_bbox'] = [0.1, 1.25]
        with tempfile.TemporaryDirectory() as directory:
            source, output = Path(directory) / 'old.json', Path(directory) / 'new.json'
            source.write_text(json.dumps(old, ensure_ascii=False), encoding='utf-8')
            subprocess.run([sys.executable, str(ROOT / 'scripts/adapt_investigation_canary_input.py'), str(source),
                            '--output', str(output), '--market', 'US', '--code', 'SYNTH', '--company', 'Synthetic Co',
                            '--exchange', 'TEST', '--source-company-id', 'controlled-synthetic'], check=True,
                           capture_output=True, text=True)
            adapted = json.loads(output.read_text(encoding='utf-8'))
        self.assertEqual(adapted['manifests'][0]['layout_bbox'], ['0.10000000', '1.25000000'])
        self.assertEqual(projection(adapted)['identity']['source_company_id'], 'controlled-synthetic')

    def test_content_hash_excludes_itself_and_detects_report_tampering(self):
        port = Port()
        asyncio.run(run_once(port))
        report = deepcopy(port.report)
        content_hash = report.pop('content_hash')
        self.assertEqual(document_hash(report), content_hash)
        report['status'] = 'unresolved'
        self.assertNotEqual(document_hash(report), content_hash)

    def test_production_report_validates_shared_schema_without_old_reading_identity(self):
        import jsonschema
        port = Port()
        asyncio.run(run_once(port))
        schema = json.loads((ROOT / 'contracts/schemas/investigation-report.schema.json').read_text(encoding='utf-8'))
        jsonschema.validate(port.report, schema)
        self.assertEqual(port.report['reading']['schema_version'], 'investigation-reading.1.0')
        self.assertNotEqual(port.report['schema_version'], 'history-report.2.8')

    def test_shared_canary_input_and_effect_schemas_match_real_fixture(self):
        import jsonschema
        value = json.loads((ROOT / 'contracts/fixtures/investigation_canary_input.json').read_text(encoding='utf-8'))
        schemas = ROOT / 'contracts/schemas'
        from referencing import Registry, Resource
        registry = Registry().with_resources([
            ('https://finrun.local/schemas/investigation-canary-input.schema.json', Resource.from_contents(json.loads((schemas / 'investigation-canary-input.schema.json').read_text(encoding='utf-8')))),
            ('https://finrun.local/schemas/investigation-effect-request.schema.json', Resource.from_contents(json.loads((schemas / 'investigation-effect-request.schema.json').read_text(encoding='utf-8')))),
        ])
        validator = jsonschema.Draft202012Validator(json.loads((schemas / 'investigation-effect-request.schema.json').read_text(encoding='utf-8')), registry=registry)
        validator.validate({'schema_version': 'investigation-effect.1', 'tool_name': 'investigation_validate_input',
                            'call_id': 'controlled', 'input_hash': document_hash(value),
                            'analysis_input': value, 'report_input': {}})


if __name__ == '__main__':
    unittest.main()
