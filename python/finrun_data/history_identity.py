"""Bounded metadata-only acquisition for a Go-owned immutable financial view."""
from __future__ import annotations
import re
import asyncio
import uuid
from .history_cache import default_service
from .history_analysis import POLICY
from .errors import DataError
from .history_model import symbol,json_bytes
from .history_analysis import acquire
from .sources import utc_now

def validate(payload):
    keys={'market','code','source_company_id','history_input_hash','previous_requests','previous_raw_bytes','remaining_seconds'}
    if not isinstance(payload,dict) or set(payload)!=keys:raise DataError('INVALID_HISTORY_INPUT','历史元数据输入字段不合法')
    if symbol(payload['market'],payload['code'])!=payload['code'] or not re.fullmatch('[a-f0-9]{64}',payload['history_input_hash']):raise DataError('INVALID_HISTORY_INPUT','历史身份或hash不合法')
    if not isinstance(payload['source_company_id'],str) or not 1<=len(payload['source_company_id'])<=128:raise DataError('INVALID_HISTORY_INPUT','来源身份不合法')
    if type(payload['previous_requests']) is not int or not 0<=payload['previous_requests']<32 or type(payload['previous_raw_bytes']) is not int or not 0<=payload['previous_raw_bytes']<12*1024*1024:raise DataError('SOURCE_BUDGET_EXCEEDED','原历史观察已无元数据剩余预算')
    if type(payload['remaining_seconds']) is not int or not 1<=payload['remaining_seconds']<=120:raise DataError('SOURCE_BUDGET_EXCEEDED','原历史观察已无元数据剩余时间')
    return payload

async def identity(payload):
    p=validate(payload);records=[];count=0
    service=default_service();directory=service.directory/'identity'/POLICY/p['history_input_hash']
    if p['market']!='CN':
        query={'market':p['market'],'code':p['code'],'purpose':'identity','max_requests':32-p['previous_requests'],'max_raw_bytes':12*1024*1024-p['previous_raw_bytes'],'max_seconds':p['remaining_seconds']}
        agent=None
        if p['market']=='US':
            from .history_provider import sec_user_agent
            agent=sec_user_agent();query['cik']=p['source_company_id']
        try:
            async with asyncio.timeout(p['remaining_seconds']):result=await acquire(query,agent)
        except DataError as error:
            try:service._save(directory/'failures',uuid.uuid4().hex+'.json',{'at':utc_now(),'code':error.code,'raw_responses':error.details.get('raw_responses',[])})
            except DataError as storage:
                storage.details.update(raw_responses=error.details.get('raw_responses',[]),prior_source_error=error.code)
                raise
            raise
        records=[{**r,'id':'metadata.'+r['id']} for r in result['records']];count=result['request_count']
    value={'schema_version':'history-identity-response.1.0','history_input_hash':p['history_input_hash'],'market':p['market'],'code':p['code'],'source_company_id':p['source_company_id'],'observed_at':utc_now(),'raw_responses':records,'request_count':count}
    try:service._save(directory,uuid.uuid4().hex+'.json',value)
    except DataError as storage:
        storage.details.update(raw_responses=records)
        raise
    return value
