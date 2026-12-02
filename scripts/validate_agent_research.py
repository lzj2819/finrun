"""A1 node/tool offline validation; new evidence per run, no live model calls."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import importlib.metadata
import json
from pathlib import Path
import subprocess
import sys
import uuid

from agent_a0_baseline import CHILD, GROUPS, sha

ROOT = Path(__file__).resolve().parents[1]
BASELINE = ROOT / 'artifacts/validation/agent-a0-20261022T081745Z-000b2b/manifest.json'


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--nodes-only', action='store_true')
    parser.add_argument('--stage', choices=['a1a', 'a1b', 'a1c', 'a1d', 'a1', 'a21', 'a22','a23','a24','a25','a26','a27'], default='a1a')
    args = parser.parse_args()
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ') + '-' + uuid.uuid4().hex[:6]
    output = ROOT / 'artifacts/validation' / ('agent-' + args.stage + '-' + stamp)
    output.mkdir(parents=True, exist_ok=False)
    files = set((ROOT / 'python/finrun_agent').rglob('*.py'))
    files.update((ROOT / 'python/finrun_tools').rglob('*.py'))
    files.update((ROOT / 'python/finrun_agent/prompts').rglob('*.md'))
    files.update((ROOT / 'contracts/fixtures').glob('research-*.json'))
    if args.stage in ('a21', 'a22','a23','a24','a25','a26','a27'):
        files.update((ROOT / 'tests/python').glob('test_research_remediation*.py'))
        files.add(ROOT / 'contracts/schemas/research-node-2.1.schema.json')
    files.update([ROOT / 'contracts/schemas/research-node.schema.json',
                  ROOT / 'contracts/schemas/research-tool-request.schema.json', ROOT / 'contracts/schemas/research-tool-response.schema.json',
                  ROOT / 'tests/python/test_research_contracts.py', ROOT / 'tests/python/test_research_prompts.py',
                  ROOT / 'tests/python/test_research_tools.py',
                  ROOT / 'tests/python/test_research_workflow.py',
                  ROOT / 'tests/python/test_research_effects.py', ROOT / 'contracts/schemas/research-effect-request.schema.json',
                  ROOT / 'scripts/agent_a0_baseline.py', ROOT / 'scripts/build_agent_image.py', Path(__file__).resolve()])
    if args.stage in ('a22','a23','a24','a25','a26','a27'):
        files.update((ROOT / 'tests/python').glob('test_research_capacity*.py'))
        files.update([ROOT / 'contracts/schemas/research-node-2.2.schema.json', ROOT / 'contracts/schemas/research-effect-request-2.2.schema.json'])
    if args.stage in ('a23','a24','a25','a26','a27'):
        files.update((ROOT/'tests/python').glob('test_research_structured*.py'))
        files.update([ROOT/'contracts/schemas/research-node-2.3.schema.json',ROOT/'contracts/schemas/research-effect-request-2.3.schema.json',ROOT/'contracts/research-errors-2.3.json'])
    if args.stage in ('a24','a25','a26','a27'):
        files.update((ROOT/'tests/python').glob('test_research_planner*.py'))
        files.update([ROOT/'contracts/schemas/research-node-2.4.schema.json',ROOT/'contracts/schemas/research-effect-request-2.4.schema.json',ROOT/'contracts/research-errors-2.4.json'])
    if args.stage in ('a25','a26','a27'):
        files.update((ROOT/'tests/python').glob('test_research_analyst*.py'))
        files.update((ROOT/'contracts/schemas').glob('*2.5*.json'))
        files.add(ROOT/'contracts/research-errors-2.5.json')
    if args.stage in ('a26','a27'):
        files.update((ROOT/'tests/python').glob('test_research_reviewer*.py'))
        files.update((ROOT/'contracts/schemas').glob('*2.6*.json'))
        files.add(ROOT/'contracts/research-errors-2.6.json')
    manifest = {'stage': args.stage + '_offline', 'created_at': datetime.now(timezone.utc).isoformat(),
                'python': sys.version, 'source_hashes': {p.relative_to(ROOT).as_posix(): sha(p) for p in sorted(files)},
                'dependencies': {}, 'external_model_calls': 0, 'external_source_requests': 0,
                'workflow_enabled': False, 'service_or_database_changes': False, 'groups': []}
    for name in ('pydantic', 'langgraph', 'openai', 'jsonschema'):
        try:
            manifest['dependencies'][name] = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            manifest['dependencies'][name] = None
    if BASELINE.exists():
        previous = json.loads(BASELINE.read_text(encoding='utf-8'))
        manifest['a0_baseline_hash'] = sha(BASELINE)
        manifest['legacy_file_hash_mismatches'] = [name for name, value in previous['source_hashes'].items()
                                                   if name.startswith(('python/', 'contracts/drafts/')) and sha(ROOT / name) != value]
    else:
        manifest['legacy_file_hash_mismatches'] = None
    groups = {'nodes': ['test_research_contracts', 'test_research_prompts']}
    if args.stage in ('a1b', 'a1c', 'a1d', 'a1', 'a21', 'a22','a23','a24','a25','a26','a27'):
        groups['tools'] = ['test_research_tools']
    if args.stage in ('a1c','a1d','a1','a21','a22','a23','a24','a25','a26','a27'):
        groups['effects'] = ['test_research_effects']
        prefix = 'test_research_workflow.ResearchWorkflowTests.'
        groups['research_budget'] = [prefix + name for name in (
            'test_four_role_graph_actual_fixed_tools_and_deterministic_rules',
            'test_single_role_invalid_output_repaired_within_shared_budget',
            'test_two_repairs_shared_across_roles_and_no_seventh_send',
            'test_reviewer_revision_repeats_analysis_and_review_six_total',
            'test_review_stop_and_insufficient_revision_budget_never_propose')]
        groups['research_pause'] = [prefix + 'test_pause_at_each_effect_and_resume_original_snapshot']
        groups['research_recovery'] = [prefix + name for name in (
            'test_completed_model_receipt_reused_after_lost_callback', 'test_unknown_model_result_never_resent',
            'test_validation_callback_loss_does_not_resend_model', 'test_cancel_at_boundary_never_dispatches_next_model',
            'test_candidate_replay_rejects_tampered_documents_and_tool_values',
            'test_checkpoint_whitelist_rejects_foreign_version_and_pending_node')]
    if args.stage in ('a21', 'a22','a23','a24','a25','a26','a27'):
        groups['remediation_contracts'] = ['test_research_remediation']
        prefix = 'test_research_remediation_workflow.Workflow21Tests.'
        groups['research_remediation_flow'] = [prefix + name for name in (
            'test_normal_three_sends_no_writer_and_actual_candidate',
            'test_hk_failure_sequence_now_completes_exactly_six_sends',
            'test_planner_only_one_retry_preserves_review_budget',
            'test_no_seventh_send_or_report_after_exhausted_revision',
            'test_review_stop_never_proposes')]
        groups['research_remediation_pause'] = [prefix + 'test_pause_before_each_effect_restores_original_snapshot']
        groups['research_remediation_recovery'] = [prefix + name for name in (
            'test_unknown_result_never_resent_after_restart',
            'test_completed_callback_loss_reuses_original_reservation')]
    if args.stage in ('a22','a23','a24','a25','a26','a27'):
        groups['capacity_contracts'] = ['test_research_capacity']
        groups['research_capacity_flow'] = ['test_research_capacity_workflow.Workflow22Tests.'+n for n in ('test_broad_plan_uses_all_four_batches_and_three_sends','test_hk_failure_sequence_now_completes_exactly_six_sends','test_no_seventh_send_or_report_after_exhausted_revision','test_normal_three_sends_no_writer_and_actual_candidate','test_planner_only_one_retry_preserves_review_budget','test_review_stop_never_proposes','test_truncation_stops_without_repeating_same_request')]
        groups['research_capacity_pause']=['test_research_capacity_workflow.Workflow22Tests.test_pause_before_each_effect_restores_original_snapshot']
        groups['research_capacity_recovery']=['test_research_capacity_workflow.Workflow22Tests.'+n for n in ('test_completed_callback_loss_reuses_original_reservation','test_unknown_result_never_resent_after_restart')]
    if args.stage in ('a23','a24','a25','a26','a27'):
        groups['structured_contracts']=['test_research_structured']
        prefix='test_research_structured_workflow.StructuredWorkflowTests.'
        groups['research_structured_flow']=[prefix+n for n in ('test_complete_broad_three_sends','test_six_sends_include_planner_repair_and_reviewer_revision','test_node_attempt_limit_is_explicit_and_does_not_consume_seventh','test_review_stop_does_not_propose')]
        groups['research_structured_recovery']=[prefix+n for n in ('test_unknown_model_result_is_not_resent','test_completed_receipt_and_validation_callback_loss_reuse_send','test_cancel_before_model_does_not_dispatch')]
        groups['research_structured_pause']=[prefix+'test_pause_every_minimal_effect_retains_frozen_snapshot']
    if args.stage in ('a24','a25','a26','a27'):
        files24=list((ROOT/'tests/python').glob('test_research_planner*.py'))
        groups['planner_contracts']=['test_research_planner']
        groups['research_planner_repair']=['test_research_planner_repair']
        prefix='test_research_planner_workflow.StructuredWorkflowTests.'
        groups['research_planner_flow']=[prefix+n for n in ('test_complete_broad_three_sends','test_six_sends_include_planner_repair_and_reviewer_revision','test_node_attempt_limit_is_explicit_and_does_not_consume_seventh','test_review_stop_does_not_propose')]
        groups['research_planner_recovery']=[prefix+n for n in ('test_unknown_model_result_is_not_resent','test_completed_receipt_and_validation_callback_loss_reuse_send','test_cancel_before_model_does_not_dispatch')]
        groups['research_planner_pause']=[prefix+'test_pause_every_minimal_effect_retains_frozen_snapshot']
    if args.stage in ('a25','a26','a27'):
        files.update((ROOT/'tests/python').glob('test_research_analyst*.py'))
        groups['analyst_contracts']=['test_research_analyst']
        groups['research_analyst_repair']=['test_research_analyst_repair']
        prefix='test_research_analyst_workflow.AnalystWorkflowTests.'
        groups['research_analyst_flow']=[prefix+n for n in ('test_complete_broad_three_sends','test_six_sends_include_planner_repair_and_reviewer_revision','test_node_attempt_limit_is_explicit_and_does_not_consume_seventh','test_review_stop_does_not_propose')]
        groups['research_analyst_recovery']=[prefix+n for n in ('test_unknown_model_result_is_not_resent','test_completed_receipt_and_validation_callback_loss_reuse_send','test_cancel_before_model_does_not_dispatch')]
        groups['research_analyst_pause']=[prefix+'test_pause_every_minimal_effect_retains_frozen_snapshot']
    if args.stage in ('a26','a27'):
        groups['reviewer_contracts']=['test_research_reviewer']
        groups['reviewer_safety']=['test_research_reviewer_repair']
        prefix='test_research_reviewer_workflow.ReviewerWorkflowTests.'
        groups['research_reviewer_flow']=[prefix+n for n in ('test_broad_complete_report_remains_three_sends','test_executable_addition_and_reviewer_recheck_complete_within_six','test_located_stop_concern_never_reaches_propose')]
        groups['research_reviewer_noop']=[prefix+n for n in ('test_unchanged_or_cosmetically_renamed_revision_stops_before_paid_review','test_changed_but_unresolved_objection_stops_without_repeat_review')]
        groups['research_reviewer_feedback']=[prefix+'test_actual_reviewer_feedback_and_safe_draft_are_needed_for_recovery',prefix+'test_reviewer_repair_pause_resume_keeps_contract_and_frozen_input']
        groups['research_reviewer_recovery']=[prefix+'test_unknown_result_is_not_resent',prefix+'test_completed_callback_loss_reuses_send_and_cancel_before_model_is_zero']
    if args.stage=='a27':
        files.update((ROOT/'tests/python').glob('test_research_envelope*.py'))
        files.update((ROOT/'contracts/schemas').glob('*2.7*.json'))
        files.add(ROOT/'contracts/research-errors-2.7.json')
        manifest['source_hashes'].update({p.relative_to(ROOT).as_posix():sha(p) for p in files})
        groups['envelope_contracts']=['test_research_envelope']
        groups['research_envelope_flow']=['test_research_envelope_workflow']
    if not args.nodes_only:
        groups.update(GROUPS)
    for name, modules in groups.items():
        graph_group = name.startswith('research_')
        child = CHILD.replace('dump_traceback_later(25,', 'dump_traceback_later(45,') if graph_group else CHILD
        timeout = 55 if graph_group else 35
        try:
            result = subprocess.run([sys.executable, '-c', child, *modules], cwd=ROOT,
                                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=timeout)
            raw, exit_code = result.stdout, result.returncode
        except subprocess.TimeoutExpired as exc:
            raw, exit_code = exc.stdout or b'', 'timeout_' + str(timeout) + 's'
        log = output / (name + '.log')
        log.write_bytes(raw)
        group = {'name': name, 'modules': modules, 'exit_code': exit_code, 'log': log.name}
        for line in raw.decode('utf-8', errors='replace').splitlines():
            if line.startswith('A0_RESULTS_JSON='):
                group['results'] = json.loads(line.split('=', 1)[1])
        manifest['groups'].append(group)
        (output / 'manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    manifest['artifact_hashes'] = {p.name: sha(p) for p in output.iterdir() if p.name != 'manifest.json'}
    (output / 'manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({'artifact_dir': output.relative_to(ROOT).as_posix(),
                      'groups': [{k: v for k, v in group.items() if k != 'results'} for group in manifest['groups']]}, ensure_ascii=False))
    return 0 if all(group['exit_code'] == 0 for group in manifest['groups']) else 1


if __name__ == '__main__':
    raise SystemExit(main())
