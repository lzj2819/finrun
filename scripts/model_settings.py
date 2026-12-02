"""Local-only model configuration. Values never appear in repr/errors/output."""
from __future__ import annotations
from dataclasses import dataclass
from pathlib import Path
import os
import re

ROOT=Path(__file__).resolve().parents[1]
ALLOWED={'DEEPSEEK_API_KEY','DEEPSEEK_MODEL'}

class ConfigurationError(Exception):
    pass

def values(path:Path)->dict[str,str]:
    if not path.exists():return {}
    if path.is_symlink() or path.stat().st_size>65536:raise ConfigurationError('CONFIG_FILE_INVALID')
    result={}
    for line in path.read_text(encoding='utf-8-sig').splitlines():
        stripped=line.strip()
        if not stripped or stripped.startswith('#'):continue
        key,sep,value=stripped.partition('=')
        if not sep or key.strip()not in ALLOWED:continue
        key=key.strip();value=value.strip()
        if key in result:raise ConfigurationError('CONFIG_DUPLICATE_KEY')
        if value.startswith(('"',"'")):
            if len(value)<2 or value[-1]!=value[0]:raise ConfigurationError('CONFIG_QUOTE_INVALID')
            value=value[1:-1]
        result[key]=value
    return result

@dataclass(frozen=True,repr=False)
class ModelSettings:
    key:str
    model:str

def load()->ModelSettings:
    data=values(ROOT/'.env')
    key=os.environ.get('DEEPSEEK_API_KEY')or data.get('DEEPSEEK_API_KEY','')
    model=os.environ.get('DEEPSEEK_MODEL')or data.get('DEEPSEEK_MODEL')or'deepseek-flash'
    if not re.fullmatch(r'[A-Za-z0-9_.:-]{16,512}',key):raise ConfigurationError('MODEL_KEY_NOT_CONFIGURED')
    if model not in ('deepseek-flash','deepseek-v4-pro'):raise ConfigurationError('MODEL_NAME_NOT_SUPPORTED')
    return ModelSettings(key,model)

def migrate_example()->dict:
    example=ROOT/'.env.example';private=ROOT/'.env'
    incoming=values(example);key=incoming.get('DEEPSEEK_API_KEY','')
    moved=False
    if key:
        if not re.fullmatch(r'[A-Za-z0-9_.:-]{16,512}',key):raise ConfigurationError('EXAMPLE_KEY_FORMAT_INVALID')
        current=values(private)
        if current.get('DEEPSEEK_API_KEY')not in(None,'',key):raise ConfigurationError('PRIVATE_CONFIG_CONFLICT')
        model=incoming.get('DEEPSEEK_MODEL')or current.get('DEEPSEEK_MODEL')or'deepseek-flash'
        if model not in ('deepseek-flash','deepseek-v4-pro'):raise ConfigurationError('MODEL_NAME_NOT_SUPPORTED')
        text=private.read_text(encoding='utf-8-sig')if private.exists()else'# Local secrets; ignored by version control.\n'
        lines=[line for line in text.splitlines()if line.partition('=')[0].strip()not in ALLOWED]
        lines+=['DEEPSEEK_API_KEY='+key,'DEEPSEEK_MODEL='+model]
        private.write_text('\n'.join(lines)+'\n',encoding='utf8')
        if values(private).get('DEEPSEEK_API_KEY')!=key:raise ConfigurationError('PRIVATE_CONFIG_WRITE_FAILED')
        lines=example.read_text(encoding='utf-8-sig').splitlines()
        example.write_text('\n'.join('DEEPSEEK_API_KEY='if line.partition('=')[0].strip()=='DEEPSEEK_API_KEY'else line for line in lines)+'\n',encoding='utf8')
        moved=True
    settings=load()
    return {'configured':True,'model':settings.model,'migrated_example':moved,'example_key_empty':not values(example).get('DEEPSEEK_API_KEY')}

if __name__=='__main__':
    import json
    try:print(json.dumps(migrate_example()))
    except(ConfigurationError,OSError,UnicodeError)as error:
        print(json.dumps({'configured':False,'error':str(error)if isinstance(error,ConfigurationError)else'CONFIG_IO_ERROR'}))
        raise SystemExit(1)
