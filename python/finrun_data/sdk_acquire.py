"""Async ownership of one fixed SDK worker; cancellation waits for its exit."""
from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import urllib.request

from .errors import DataError
from .quota import secure_directory


async def acquire(payload: dict, user_agent: str | None = None) -> dict:
    root = Path(__file__).resolve().parents[2]
    configured = os.environ.get('FINRUN_SDK_PYTHON')
    candidates = [Path(configured)] if configured else [root/'.venv-data/Scripts/python.exe', root/'.venv-data/bin/python', root/'.cache/sdk-evaluation-venv/Scripts/python.exe', Path(sys.executable)]
    executable = next((p for p in candidates if p.is_file()), None)
    if executable is None:
        raise DataError('SDK_NOT_CONFIGURED', '请安装固定版本AKShare/EdgarTools并设置FINRUN_SDK_PYTHON')
    configured_work = os.environ.get('FINRUN_SDK_WORK_DIR')
    workroot = Path(configured_work) if configured_work else root/'.cache/sdk-worker'
    if not workroot.is_absolute():
        raise DataError('SDK_WORKSPACE_INVALID', 'SDK临时目录超出项目工作区')
    secure_directory(workroot)
    if not configured_work and not workroot.resolve().is_relative_to(root.resolve()):
        raise DataError('SDK_WORKSPACE_INVALID', 'SDK临时目录超出项目工作区')
    work = Path(tempfile.mkdtemp(dir=workroot)).resolve()
    env = {key:value for key,value in os.environ.items() if key.upper() in {'SYSTEMROOT','WINDIR','PATH','TEMP','TMP','LANG','LC_ALL','SSL_CERT_FILE','REQUESTS_CA_BUNDLE','HTTP_PROXY','HTTPS_PROXY','ALL_PROXY','NO_PROXY'}}
    for key,value in urllib.request.getproxies().items():
        if key in ('http','https'):
            env[key+'_proxy'] = value
    env.update(PYTHONPATH=str(root/'python'), PYTHONIOENCODING='utf-8', EDGAR_LOCAL_DATA_DIR=str(work), HOME=str(work), USERPROFILE=str(work))
    if user_agent:
        env['SEC_USER_AGENT'] = user_agent
    process = None
    try:
        process = await asyncio.create_subprocess_exec(str(executable), '-m', 'finrun_data.sdk_worker',
                    stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL, env=env, cwd=root)
        async with asyncio.timeout(min(110, max(1, payload.get('max_seconds', 110)))):
            process.stdin.write(json.dumps(payload).encode('utf-8'))
            await process.stdin.drain()
            process.stdin.close()
            chunks, size = [], 0
            while chunk := await process.stdout.read(65536):
                size += len(chunk)
                if size > 24 * 1024 * 1024:
                    raise DataError('SOURCE_RESPONSE_TOO_LARGE', 'SDK进程输出超过上限')
                chunks.append(chunk)
            await process.wait()
        try:
            result = json.loads(b''.join(chunks))
        except (ValueError, UnicodeError) as exc:
            raise DataError('SDK_PROTOCOL_FAILED', 'SDK进程没有返回有效数据') from exc
        if result.get('status') != 'ok' or process.returncode != 0:
            code = result.get('error_code','SDK_ACQUISITION_FAILED')
            raise DataError(code, '现成SDK取数未完成，已停止；原始响应可供核对', {'raw_responses':result.get('records',[])})
        return result
    except TimeoutError as exc:
        raise DataError('SDK_TIMEOUT', 'SDK取数达到时限，已终止所属进程') from exc
    finally:
        if process is not None and process.returncode is None:
            process.kill()
            await process.wait()
        if work.is_relative_to(workroot.resolve()) and work.parent == workroot.resolve() and not work.is_symlink():
            shutil.rmtree(work)
