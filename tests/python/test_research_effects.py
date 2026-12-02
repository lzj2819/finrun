"""Fixed effect wire/protocol checks; these do not execute Docker or models."""
from __future__ import annotations

import copy
import json
import os
from pathlib import Path
import subprocess
import queue
import threading
import sys
import unittest

from test_research_tools import ROOT, session_plan
from finrun_agent.model import AgentError
from finrun_agent.research_effects import execute, SAFE_REPAIR_CODES
from finrun_tools.history_metrics import canonical


def request():
    session, plan, _ = session_plan()
    response = {'model': 'controlled', 'message': {'role': 'assistant', 'content': canonical(plan).decode('utf-8')}, 'finish_reason': 'stop', 'usage': None}
    return {'schema_version': 'research-effect.2.0', 'tool_name': 'research_validate_node', 'call_id': 'controlled-node',
            'input_hash': session.context.binding.input_hash, 'analysis_input': session._data.analysis_input,
            'report_input': {'binding': session.context.binding.model_dump(mode='json'), 'node': 'planner', 'response': response,
                             'documents': {}, 'tool_results': [], 'provenance': {'node': 'planner', 'model_step': 'r_planner_1', 'model_ref': 'a' * 64, 'node_refs': {}, 'tool_refs': {}}}}


class ResearchEffectTests(unittest.TestCase):
    def test_cli_returns_a_frame_without_waiting_for_stdin_eof(self):
        value=request()
        env={**os.environ,'PYTHONPATH':str(ROOT/'python'),'PYTHONDONTWRITEBYTECODE':'1'}
        process=subprocess.Popen([sys.executable,'-m','finrun_agent.research_effects',value['tool_name']],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,env=env)
        result=queue.Queue()
        try:
            process.stdin.write(canonical(value)+b'\n');process.stdin.flush()
            threading.Thread(target=lambda:result.put(process.stdout.readline()),daemon=True).start()
            frame=result.get(timeout=8)
            self.assertTrue(json.loads(frame)['result']['accepted'])
            self.assertEqual(process.wait(timeout=3),0)
        finally:
            if process.poll() is None:process.kill();process.wait(timeout=3)
            for stream in (process.stdin,process.stdout,process.stderr):stream.close()

    def test_valid_model_is_parsed_by_fixed_effect_and_provenance_preserved(self):
        value = request()
        result = execute(value['tool_name'], value)
        self.assertEqual(result['status'], 'ok')
        self.assertTrue(result['result']['accepted'])
        self.assertEqual(result['result']['provenance'], value['report_input']['provenance'])

    def test_invalid_model_outputs_are_repairable_rejections_not_effect_failures(self):
        for mutate in (
            lambda r: r['message'].update(content=None),
            lambda r: r['message'].update(content='{"x":1,"x":2}'),
            lambda r: r.update(finish_reason='length'),
            lambda r: r['message'].update(content='{}'),
            lambda r: r['message'].update(tool_calls=[{'function': {'name': 'shell'}}]),
        ):
            value = request()
            mutate(value['report_input']['response'])
            result = execute(value['tool_name'], value)['result']
            self.assertFalse(result['accepted'])
            self.assertIn(result['error_code'], SAFE_REPAIR_CODES)
            self.assertIsNone(result['document'])

    def test_planner_relation_errors_keep_the_specific_safe_repair_code(self):
        for kind in ('RESEARCH_TOOL_UNPLANNED_METRIC','RESEARCH_TOOL_PERIOD_MISMATCH'):
            value=request();plan=json.loads(value['report_input']['response']['message']['content'])
            if kind=='RESEARCH_TOOL_UNPLANNED_METRIC':
                plan['tool_intents'][0]['metric_refs'].append('2025-12-31:cashflow_profit_coverage')
                plan['tool_intents'][0]['period_ids'].append('2025-12-31')
            else:plan['tool_intents'][0]['period_ids']=['2025-12-31']
            value['report_input']['response']['message']['content']=json.dumps(plan)
            checked=execute(value['tool_name'],value)['result']
            self.assertFalse(checked['accepted']);self.assertEqual(checked['error_code'],kind)

    def test_wrong_snapshot_binding_extra_input_and_untrusted_parent_fail_closed(self):
        for mutate in (
            lambda r: r.update(input_hash='b' * 64),
            lambda r: r.update(command='shell'),
            lambda r: r['report_input']['binding'].update(input_hash='b' * 64),
            lambda r: r['report_input'].update(documents={'planner': {}}),
        ):
            value = request()
            mutate(value)
            with self.assertRaises(AgentError):
                execute(value['tool_name'], value)

    def test_real_cli_success_and_frame_rejections(self):
        value = request()
        env = os.environ.copy()
        env.update(PYTHONPATH=str(ROOT / 'python'), PYTHONDONTWRITEBYTECODE='1')
        command = [sys.executable, '-m', 'finrun_agent.research_effects', value['tool_name']]
        raw = canonical(value) + b'\n'
        success = subprocess.run(command, input=raw, capture_output=True, env=env, timeout=15)
        self.assertEqual(success.returncode, 0, success.stderr)
        self.assertEqual(json.loads(success.stdout), execute(value['tool_name'], value))
        for bad in (b'{"x":1,"x":2}\n', canonical(value)):
            result = subprocess.run(command, input=bad, capture_output=True, env=env, timeout=15)
            self.assertEqual(result.returncode, 1)
            self.assertEqual(json.loads(result.stdout)['error']['code'], 'RESEARCH_EFFECT_REJECTED')

    def test_shared_effect_schema_resolves_frozen_source_and_node_contracts(self):
        import jsonschema
        from referencing import Registry, Resource
        schema_files = list((ROOT / 'contracts/schemas').glob('*.json'))
        schemas = [json.loads(p.read_text(encoding='utf-8')) for p in schema_files]
        registry = Registry().with_resources((schema['$id'], Resource.from_contents(schema)) for schema in schemas if '$id' in schema)
        schema = json.loads((ROOT / 'contracts/schemas/research-effect-request.schema.json').read_text(encoding='utf-8'))
        validator = jsonschema.Draft202012Validator(schema, registry=registry)
        validator.validate(request())
        value = request()
        value['tool_name'] = 'research_shell'
        self.assertFalse(validator.is_valid(value))


if __name__ == '__main__':
    unittest.main()
