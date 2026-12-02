"""Agent source-onboarding CLI (附J direction 3): propose → verify → confirm.

Three explicit stages; nothing is wired into any runtime path:

  propose  one agent attempt (≤2 sends) against golden samples → proposal.json
  verify   deterministic judge (finrun_data.source_mapping.verify_proposal)
  confirm  human gate: re-verify, then write contracts/mappings/<source>.json

The confirmed mapping document is a versioned artifact for humans to turn
into a deterministic finrun_data mapping later; the runtime still fails
closed on unknown sources. Live use:

  python scripts/agent_source_onboarding.py propose \
      --samples contracts/fixtures/source-mapping-synthetic.json --out artifacts/onboarding/proposal.json
  python scripts/agent_source_onboarding.py verify \
      --proposal artifacts/onboarding/proposal.json --samples contracts/fixtures/source-mapping-synthetic.json
  python scripts/agent_source_onboarding.py confirm \
      --proposal artifacts/onboarding/proposal.json --samples contracts/fixtures/source-mapping-synthetic.json
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'python'))

from finrun_data.source_mapping import MappingSample, SourceMappingProposal, verify_proposal  # noqa: E402


def load_samples(path: Path) -> list[MappingSample]:
    data = json.loads(path.read_text(encoding='utf-8'))
    samples = data['samples'] if 'samples' in data else data
    return [MappingSample.model_validate(sample) for sample in samples]


def cmd_propose(args) -> int:
    from finrun_agent.model import ModelConfig
    from finrun_agent.source_mapping_proposer import propose_mapping
    sys.path.insert(0, str(ROOT / 'scripts'))
    from model_settings import load as load_settings
    settings = load_settings()
    samples = load_samples(Path(args.samples))
    result = asyncio.run(propose_mapping(
        ModelConfig(api_key=settings.key, model=settings.model), samples))
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, ensure_ascii=False, indent=1, sort_keys=True) + '\n', encoding='utf-8')
    print(f"proposal written: {out} (model={result['provenance']['model']} "
          f"sends={result['provenance']['sends']}) — NOT verified yet; run verify next")
    return 0


def _verify(proposal_path: Path, samples_path: Path) -> tuple[dict, list[MappingSample]]:
    proposal = SourceMappingProposal.model_validate(
        json.loads(proposal_path.read_text(encoding='utf-8')))
    samples = load_samples(samples_path)
    return verify_proposal(proposal, samples), samples


def cmd_verify(args) -> int:
    verdict, _ = _verify(Path(args.proposal), Path(args.samples))
    for failure in verdict['failures']:
        print(f"MISMATCH {failure['sample_id']}/{failure['side']}/{failure['field']}: "
              f"expected={failure['expected']} actual={failure['actual']}")
    print(f"verdict: {'PASS' if verdict['passed'] else 'FAIL'} "
          f"({verdict['checked']} field checks, {len(verdict['failures'])} failures)")
    return 0 if verdict['passed'] else 1


def cmd_confirm(args) -> int:
    verdict, samples = _verify(Path(args.proposal), Path(args.samples))
    if not verdict['passed']:
        for failure in verdict['failures']:
            print(f"MISMATCH {failure['sample_id']}/{failure['side']}/{failure['field']}")
        print('refused: proposal does not pass verification; nothing confirmed')
        return 1
    proposal = SourceMappingProposal.model_validate(
        json.loads(Path(args.proposal).read_text(encoding='utf-8')))
    samples_sha256 = hashlib.sha256(Path(args.samples).read_bytes()).hexdigest()
    mapping = {'schema_version': 'source-mapping-confirmed.1',
               'proposal': proposal.model_dump(mode='json'),
               'verified': {'checks': verdict['checked'], 'samples_sha256': samples_sha256},
               'human_confirmed': True,
               'note': '人工确认的映射文档；运行时数据层仍对未知来源 fail-closed，'
                       '接入需在 finrun_data 落确定性映射并配套黄金样例回归。'}
    out = Path(args.out) if args.out else ROOT / 'contracts/mappings' / f"{proposal.source_id}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(mapping, ensure_ascii=False, indent=1, sort_keys=True) + '\n', encoding='utf-8')
    print(f"confirmed mapping written: {out} ({verdict['checked']} checks vs {len(samples)} samples)")
    return 0


def main() -> int:
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    propose = sub.add_parser('propose')
    propose.add_argument('--samples', required=True)
    propose.add_argument('--out', required=True)
    propose.set_defaults(func=cmd_propose)
    verify = sub.add_parser('verify')
    verify.add_argument('--proposal', required=True)
    verify.add_argument('--samples', required=True)
    verify.set_defaults(func=cmd_verify)
    confirm = sub.add_parser('confirm')
    confirm.add_argument('--proposal', required=True)
    confirm.add_argument('--samples', required=True)
    confirm.add_argument('--out', default=None, help='override the confirmed-mapping output path')
    confirm.set_defaults(func=cmd_confirm)
    args = parser.parse_args()
    return args.func(args)


if __name__ == '__main__':
    raise SystemExit(main())
