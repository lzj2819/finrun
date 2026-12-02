"""Recompute descriptive live smoke metrics from hash-bound public evidence; no calls."""
import argparse
from collections import Counter
import csv
from datetime import datetime
import hashlib,json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
CATALOG=ROOT/'docs/evaluation/live-batches-20261026.json'

def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def provider_usage(replies):
 keys=('prompt_tokens','completion_tokens','total_tokens')
 complete=all(isinstance(s.get('usage'),dict) and all(type(s['usage'].get(k)) is int and s['usage'][k]>=0 for k in keys) for s in replies)
 return complete,{key:sum(s['usage'][key] for s in replies) if complete else None for key in keys}

def load_batch(descriptor,root=ROOT):
 path=(root/descriptor['manifest']).resolve()
 if not path.is_relative_to((root/'artifacts/validation').resolve()) or path.name!='manifest.json' or sha(path)!=descriptor['sha256']:raise ValueError('Manifest path/hash mismatch')
 manifest=json.loads(path.read_text(encoding='utf8'))
 if manifest['scope'] not in ('agent-a27-live-20261025','agent-a28-reader-live-20261026','agent-a28-reader-recovery-live-20261026','agent-a28-reading3-live-20261026'):raise ValueError('Unrecognized live scope')
 rows=[];inputs={'manifest':{'path':descriptor['manifest'],'sha256':descriptor['sha256']}}
 for market in descriptor['markets']:
  name=market+'-detail.json';detail_path=path.parent/name
  expected=manifest['artifact_sha256'][name]
  if sha(detail_path)!=expected:raise ValueError('Detail hash mismatch: '+name)
  inputs[name]={'path':detail_path.relative_to(root).as_posix(),'sha256':expected}
  detail=json.loads(detail_path.read_text(encoding='utf8'));run=detail['run'];trace=detail.get('data',{}).get('trace',{})
  if trace.get('truncated'):raise ValueError('Truncated trace cannot support complete aggregation')
  steps=[s for s in trace.get('steps',[]) if s['kind']=='model']
  replied=[s for s in steps if s.get('status')=='completed' and s.get('result_ref') and s.get('execution_exited')]
  reserved=run['model_budget_used']
  if reserved!=trace.get('model_sends_reserved',reserved) or len(replied)>reserved:raise ValueError('Reservation/trace mismatch')
  rejects=Counter(s['validation_code'] for s in trace.get('steps',[]) if s.get('accepted') is False and s.get('validation_code'))
  usage_complete,usage=provider_usage(replied)
  start=datetime.fromisoformat(run['created_at']);end=datetime.fromisoformat(run['updated_at'])
  report=detail.get('data',{}).get('report')
  if report and report.get('metadata',{}).get('model_mode')!='live':raise ValueError('Mock report cannot enter live metrics')
  rows.append({'batch':manifest['scope'],'label':descriptor['label'],'market':market,'code':run['code'],'prompt_version':descriptor['prompt_version'],'run_id':run['id'],'snapshot_ref':run.get('snapshot_ref'),
   'terminal_status':run['status'],'formal_report_success':run['status']=='succeeded' and bool(report and report.get('formal_report')),
   'send_reservations':reserved,'confirmed_model_replies':len(replied),'reservations_without_confirmed_reply':reserved-len(replied),
   'known_failed_model_operations':sum(s.get('status')=='failed' for s in steps),'active_seconds':run['active_elapsed_us']/1e6,'end_to_end_wall_seconds':(end-start).total_seconds(),
   'provider_usage_complete':usage_complete,**usage,'validation_rejection_counts':dict(sorted(rejects.items())),'terminal_error_code':detail.get('error_code'),'sample_note':descriptor['sample_note']})
 if len(rows)!=manifest['durable_budget']['runs'] or sum(r['send_reservations'] for r in rows)!=manifest['durable_budget']['sends_reserved']:raise ValueError('Incomplete denominator or budget mismatch')
 return rows,inputs

def load_evaluation(descriptors,root=ROOT):
 rows=[];sources={};seen_batches=set();seen_runs=set()
 for descriptor in descriptors:
  if set(descriptor['markets'])!={'CN','HK','US'} or len(descriptor['markets'])!=3:raise ValueError('Exactly three market samples required')
  current,inputs=load_batch(descriptor,root)
  scope=current[0]['batch']
  if scope in seen_batches:raise ValueError('Duplicate batch scope')
  seen_batches.add(scope)
  for row in current:
   if row['run_id'] in seen_runs:raise ValueError('Duplicate run_id')
   seen_runs.add(row['run_id'])
  rows.extend(current);sources[descriptor['manifest']]=inputs
 return rows,sources


def new_descriptor(path):
 path=path.resolve();manifest=json.loads(path.read_text(encoding='utf8'))
 if manifest['scope']!='agent-a28-reading3-live-20261026':raise ValueError('--new-manifest requires the new reading3 scope')
 return {'label':'reading3新独立试跑','prompt_version':'research-nodes.2.8','manifest':path.relative_to(ROOT).as_posix(),'sha256':sha(path),'markets':['CN','HK','US'],'sample_note':'同一三家固定冻结输入的新独立冒烟批次；不是严格AB或泛化评测。'}


def summarize(rows):
 out=[]
 for batch in dict.fromkeys(r['batch'] for r in rows):
  members=[r for r in rows if r['batch']==batch];rejects=Counter()
  for r in members:rejects.update(r['validation_rejection_counts'])
  n=len(members);success=sum(r['formal_report_success'] for r in members)
  out.append({'batch':batch,'runs':n,'formal_report_successes':success,'failed_or_other_runs':n-success,'observed_smoke_success_fraction':f'{success}/{n}',
    **{k:sum(r[k] for r in members) for k in ('send_reservations','confirmed_model_replies','reservations_without_confirmed_reply','active_seconds','end_to_end_wall_seconds')},
    **{k:sum(r[k] for r in members) if all(r[k] is not None for r in members) else None for k in ('prompt_tokens','completion_tokens','total_tokens')},'validation_rejection_counts':dict(sorted(rejects.items()))})
 return out

def main():
 parser=argparse.ArgumentParser();parser.add_argument('--output',required=True);parser.add_argument('--new-manifest');args=parser.parse_args()
 descriptors=json.loads(CATALOG.read_text(encoding='utf8'))['batches']
 if args.new_manifest:descriptors.append(new_descriptor(Path(args.new_manifest)))
 rows,sources=load_evaluation(descriptors)
 batches=summarize(rows)
 target=Path(args.output).resolve();target.mkdir(parents=True,exist_ok=False)
 record={'schema_version':'finrun-evaluation.1.0','live_model_calls':0,'source_requests':0,'evidence_sources':sources,'catalog_sha256':sha(CATALOG),'rows':rows,'batches':batches,
 'limitations':['固定每市场一家公司、小样本非随机；只描述端到端冒烟结果。','不同提示词/合同/时间和失败机制，不能称严格AB或泛化质量改善。','程序重建一致不是金融分析准确率。发送预留与确认回复分开，不推断是否计费。tokens不是金额。','active_seconds为运行活动耗时；end_to_end_wall_seconds为created_at到updated_at，含排队/控制等；updated_at并非专门的终止时间戳，非纯模型耗时。','校验拒绝按每次节点拒绝计数，修复成功的拒绝仍保留；terminal_error_code单独列示。']}
 (target/'metrics.json').write_text(json.dumps(record,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
 with (target/'runs.csv').open('w',encoding='utf-8-sig',newline='') as f:
  writer=csv.DictWriter(f,fieldnames=list(rows[0]));writer.writeheader();writer.writerows({**r,'validation_rejection_counts':json.dumps(r['validation_rejection_counts'],ensure_ascii=False)} for r in rows)
 lines=['# 固定三市场真实冒烟评测','', '使用已有不可变证据重算，零模型/来源请求。所有失败进入所属批次分母，mock结果不混入。','', '| 批次 | 正式报告 / 全部run | 发送预留 / 确认回复 | 活动秒数 | 创建至记录更新时间秒数合计 | tokens |','| --- | --- | --- | --- | --- | --- |']
 for b in batches:lines.append(f"| {b['batch']} | {b['observed_smoke_success_fraction']} | {b['send_reservations']} / {b['confirmed_model_replies']} | {b['active_seconds']:.3f} | {b['end_to_end_wall_seconds']:.3f} | {b['total_tokens']} |")
 lines+=['','## 解释边界','',*('- '+x for x in record['limitations']),'','逐run指标见runs.csv；校验拒绝类型、输入路径和SHA256见metrics.json。','', '复现：`python scripts/evaluate_live_reports.py --output NEW_EMPTY_DIRECTORY`；新批次完成后显式加 `--new-manifest PATH`。']
 (target/'report.md').write_text('\n'.join(lines)+'\n',encoding='utf8')
 print(json.dumps({'result':'pass','path':str(target),'batches':batches},ensure_ascii=False))
if __name__=='__main__':main()
