"""Versioned CN policy keeps acquisition separate from research eligibility."""
import base64
import copy
import hashlib
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'python'))
from finrun_data.errors import DataError
from finrun_data.history_analysis import classify_cn, derive_metadata
from finrun_data.history_model import CN_INDUSTRY_POLICY, CN_INDUSTRY_POLICY_V2
from finrun_data.history_provider import normalize_cn, replay
from test_history_data import cn_envelope, record, NOW, END


def new_cn_envelope(industry='未来新增分类', template='4', version=CN_INDUSTRY_POLICY_V2):
    base = cn_envelope()
    context = copy.deepcopy(base['normalization_context'])
    company = context['company']
    company.update(industry=(industry or '').split('-')[-1].strip(), company_type=template,
                   industry_mapping_version=version)
    raw = (f'<input id="hidctype" value="{template}"><input id="secuCode123" value="600036.SH">'
           '<input id="sCode123" value="SH600036">').encode()
    type_record = {'id': 'controlled.type', 'kind': 'company_type', 'provider': 'controlled',
                   'request': {'url': 'https://example.invalid'}, 'body_base64': base64.b64encode(raw).decode(),
                   'sha256': hashlib.sha256(raw).hexdigest(), 'bytes': len(raw)}
    profile = record('company_info', {'jbzl': [{'SECURITY_CODE': '600036', 'SECUCODE': '600036.SH', 'EM2016': industry}]})
    responses = base['raw_responses'] + [type_record, profile]
    context['request_count'] = len(responses)
    return normalize_cn(company, [END], responses, context)


class CNIndustryPolicyTests(unittest.TestCase):
    def test_new_cross_language_fixture_obeys_analysis_schema(self):
        from jsonschema import Draft202012Validator
        root = Path(__file__).resolve().parents[2]
        fixture = json.loads((root / 'contracts/fixtures/history-analysis-cn-unknown-v2-controlled.json').read_text(encoding='utf-8'))
        schema = json.loads((root / 'contracts/schemas/history-analysis-envelope.schema.json').read_text(encoding='utf-8'))
        Draft202012Validator(schema).validate(fixture)
        from finrun_data.history_analysis import validate_analysis
        validate_analysis(fixture)

    def test_policy_cases_and_cross_language_fixture(self):
        cases = [('4', '白酒Ⅱ', 'nonfinancial'), ('4', '未来新增分类', 'unconfirmed'),
                 ('4', None, 'unconfirmed'), ('4', '多元金融', 'financial'),
                 ('3', '银行', 'financial'), ('3', '白酒Ⅱ', 'unconfirmed'),
                 ('9', '银行', 'unconfirmed')]
        for template, industry, expected in cases:
            with self.subTest(template=template, industry=industry):
                self.assertEqual(classify_cn(template, industry), expected)
                env = new_cn_envelope(industry, template)
                self.assertEqual(derive_metadata(env, [], NOW.isoformat())['eligibility']['state'], expected)
                self.assertEqual(replay(env)['dataset'], env['dataset'])

    def test_profile_identity_and_industry_are_verified(self):
        env = new_cn_envelope()
        env['dataset']['company']['industry'] = '白酒Ⅱ'
        with self.assertRaises(DataError):
            derive_metadata(env, [], NOW.isoformat())

    def test_house_construction_is_a_pinned_v3_addition(self):
        industry = '建筑-建筑施工-房屋建筑'
        for version, policy, state in [
            (CN_INDUSTRY_POLICY_V2, 'history-identity-fiscal.2', 'unconfirmed'),
            (CN_INDUSTRY_POLICY, 'history-identity-fiscal.3', 'nonfinancial'),
        ]:
            with self.subTest(version=version):
                original = new_cn_envelope(industry, version=version)
                rebuilt = replay(original)
                self.assertEqual(rebuilt['dataset'], original['dataset'])
                metadata = derive_metadata(rebuilt, [], NOW.isoformat())
                self.assertEqual(metadata['policy_version'], policy)
                self.assertEqual(metadata['eligibility']['state'], state)
        self.assertEqual(classify_cn('4', '金融科技-房屋建筑'), 'financial')
        self.assertEqual(classify_cn('4', '房屋建筑新分类'), 'unconfirmed')

