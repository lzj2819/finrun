"""Three-role provider request contract. Offline SDK capture only in this build."""
import copy
import json
from pathlib import Path
import zipfile
import hashlib

from .evidence_workflow_v4 import VERSION, PROMPTS as BASE_PROMPTS, BOUNDARY
from copy import deepcopy
PROMPTS = deepcopy(BASE_PROMPTS)
PROMPTS['analyst'] += ' 限制和冲突说明也不得书写裸数字或占位符，使用本期、上期和附注名称；数值仅放在已绑定的正文或程序期间字段。'
PROMPTS["analyst"] += "\n提交时先原样保留 numeric_claim_templates 中三条基础声明，可为其 question_refs 添加合法补充问题；再写公司解释、综合和未验证项。不得自行改写模板数值或期间。数值声明必须使用实际占位符语法 {{fact:ID}} 或 {{calculation:ID}}，ID 必须来自给定 facts 或 calculations；只允许现有三个基础领域的绑定数值。text_zh 中占位符之外禁止所有阿拉伯数字，包括日期、章节号、产品名称；使用本期、上期、管理层讨论分析和无数字的业务称呼（例如办公云业务）。表格中未绑定的数字只能作定性公司解释或标记未验证，不得创造计算或财务定义。聚焦三个基础领域变化、相关公司解释与未知项，不逐表转录；在覆盖所有基础和补充问题前提下尽量不超过八条精炼声明。美元金额的 gross margin 是毛利额；gross margin percentage 是毛利率，二者不可混淆。"
PROMPTS["reviewer"] += "\n检查美元金额的 gross margin 为毛利额，gross margin percentage 为毛利率，二者不可混淆。terminology_flags 非空时必须 revise，要求逐项核对原文并修正。"
from .model import strict_object

ADAPTER_VERSION = 'evidence-bc-candidate-adapter.2'
CANDIDATE_PROMPT_VERSION = 'evidence-bc-candidate-prompt.2'
ROOT = Path(__file__).resolve().parents[2]
SCHEMA_PATH = ROOT / 'contracts/schemas/financial-evidence-workflow.v4.schema.json'
TOKENIZER_PATH = ROOT / 'artifacts/validation/financial-evidence-provider-capacity-20261102-r1/official-tokenizer.zip'
TOKENIZER_SHA = 'e7310d1dafe0a86d8a5629fe78a7c763760f651db9b8682718a1781dcd6fe495'
ROLE_BRANCHES = {'planner': [0], 'analyst': [1, 2], 'reviewer': [3]}


def canonical(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()


def role_schema(role):
    if role not in ROLE_BRANCHES:
        raise ValueError('INVALID_ROLE')
    schema = json.loads(SCHEMA_PATH.read_text(encoding='utf8'))
    return {'$schema': schema['$schema'], '$defs': schema['$defs'],
            'oneOf': [schema['oneOf'][i] for i in ROLE_BRANCHES[role]]}


def encode(role, request):
    if request.get('role') != role or request.get('version') != VERSION:
        raise ValueError('ROLE_OR_VERSION_MISMATCH')
    schema = role_schema(role)
    return {'model': 'deepseek-flash', 'stream': False, 'temperature': 0,
            'max_tokens': 4096, 'response_format': {'type': 'json_object'},
            'extra_body': {'thinking': {'type': 'disabled'}},
            'messages': [{'role': 'system', 'content': PROMPTS[role] + '\n' + BOUNDARY +
                          '\n只输出符合以下合同的JSON，不得添加合同以外字段。\n' + canonical(schema).decode()},
                         {'role': 'user', 'content': canonical(copy.deepcopy(request)).decode()}]}


def decode(role, content, finish_reason='stop', tool_calls=None):
    import jsonschema
    if finish_reason != 'stop' or tool_calls:
        raise ValueError('INCOMPLETE_OR_TOOL_REPLY')
    reply = strict_object(content, max_bytes=2 * 1024 * 1024)
    jsonschema.Draft202012Validator(role_schema(role)).validate(reply)
    return reply


class OfficialOfflineCounter:
    def __init__(self):
        from tokenizers import Tokenizer
        from jinja2.sandbox import SandboxedEnvironment
        raw = TOKENIZER_PATH.read_bytes()
        if hashlib.sha256(raw).hexdigest() != TOKENIZER_SHA:
            raise ValueError('TOKENIZER_HASH_MISMATCH')
        with zipfile.ZipFile(TOKENIZER_PATH) as archive:
            self.config = json.loads(archive.read('deepseek_v4_tokenizer/tokenizer_config.json'))
            self.tokenizer = Tokenizer.from_str(archive.read('deepseek_v4_tokenizer/tokenizer.json').decode())
        self.tokenizer.no_truncation()
        self.tokenizer.no_padding()
        self.template = SandboxedEnvironment().from_string(self.config['chat_template'])

    def count(self, messages):
        rendered = self.template.render(messages=messages, bos_token=self.config['bos_token']['content'], add_generation_prompt=True)
        return len(self.tokenizer.encode(rendered, add_special_tokens=False).ids)


def capture(role, request, counter, mock_reply=None):
    """One real SDK serialization, zero sockets; no credentials or live switch."""
    import openai
    import httpx
    sdk_request = encode(role, request)
    captured = []
    def respond(http_request):
        if str(http_request.url) != 'https://api.deepseek.com/chat/completions':
            raise ValueError('ENDPOINT_MISMATCH')
        captured.append(bytes(http_request.content))
        choices = [] if mock_reply is None else [{'index': 0, 'finish_reason': 'stop',
                   'message': {'role': 'assistant', 'content': canonical(mock_reply).decode()}}]
        return httpx.Response(200, json={'id': 'offline-role-capture', 'object': 'chat.completion', 'created': 0,
                                       'model': 'deepseek-flash', 'choices': choices})
    with httpx.Client(transport=httpx.MockTransport(respond), trust_env=False) as http:
        with openai.OpenAI(api_key='offline-not-a-real-key', base_url='https://api.deepseek.com',
                           http_client=http, max_retries=0, timeout=30) as client:
            completion = client.chat.completions.create(**sdk_request)
    if len(captured) != 1:
        raise ValueError('UNEXPECTED_SEND_COUNT')
    tokens = counter.count(sdk_request['messages'])
    decoded_hash = None
    if mock_reply is not None:
        choice = completion.choices[0]
        decoded = decode(role, choice.message.content, choice.finish_reason, choice.message.tool_calls)
        decoded_hash = hashlib.sha256(canonical(decoded)).hexdigest()
    return captured[0], {'adapter_version': ADAPTER_VERSION, 'role': role,
                         'request_sha256': hashlib.sha256(canonical(request)).hexdigest(),
                         'wire_bytes': len(captured[0]), 'offline_tokens': tokens,
                         'byte_limit': 524288, 'input_token_limit': 24000, 'output_token_limit': 4096,
                         'safety_headroom_tokens': 128, 'capacity_passed_locally': len(captured[0]) <= 524288 and tokens + 128 <= 24000,
                         'network_requests': 0, 'real_model_sends': 0,
                         'mock_reply_decoded_sha256': decoded_hash,
                         'server_tokenizer_equivalence_verified': False, 'live_execution_allowed': False}
