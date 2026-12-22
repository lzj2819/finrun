"""Host-side management for the trusted filing worker. Never kill a process by PID."""
from __future__ import annotations

from contextlib import contextmanager
from errno import EACCES, EAGAIN, EDEADLK
from hashlib import sha256
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]


@contextmanager
def exclusive(path):
    with path.open('a+b') as stream:
        try:
            if os.name == 'nt':
                import msvcrt
                stream.seek(0)
                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            if exc.errno not in (EACCES, EAGAIN, EDEADLK):
                raise
            yield False
        else:
            yield True


class FilingWorker:
    def __init__(self, queue, evidence, cache):
        self.paths = [Path(p).resolve() for p in (queue, evidence, cache)]
        names = [os.path.normcase(str(p)) for p in self.paths]
        key = sha256(names[0].encode()).hexdigest()
        self.binding = sha256(json.dumps(names).encode()).hexdigest()
        self.home = ROOT / '.cache' / 'filing-workers' / key
        self.lock = self.home / 'running.lock'
        self.heartbeat = self.home / 'heartbeat.json'
        self.stop_file = self.home / 'stop.json'

    def read(self):
        try:
            return json.loads(self.heartbeat.read_bytes())
        except (OSError, ValueError):
            return {}

    def state(self):
        if not self.lock.exists():
            return 'stopped'
        with exclusive(self.lock) as free:
            if free:
                return 'stopped'
        info = self.read()
        if not info:
            return 'starting'
        if info.get('binding') != self.binding:
            return 'conflict'
        if time.time() - info.get('time', 0) > 180:
            return 'unresponsive'
        return 'ready'

    def pulse(self, instance):
        tmp = self.home / 'heartbeat.tmp'
        tmp.write_text(json.dumps(dict(time=time.time(), pid=os.getpid(),
                                       binding=self.binding, instance=instance)), encoding='utf8')
        tmp.replace(self.heartbeat)

    def stopping(self, instance):
        try:
            return self.stop_file.read_text('ascii') == instance
        except FileNotFoundError:
            return False

    def start(self):
        state = self.state()
        if state != 'stopped':
            return state
        queue, evidence, cache = self.paths
        cache.mkdir(parents=True, exist_ok=True)
        self.home.mkdir(parents=True, exist_ok=True)
        command = [sys.executable, '-B', str(ROOT / 'scripts/prepare_cninfo_investigation_queue.py'),
                   '--queue-dir', str(queue), '--output-dir', str(evidence), '--cache-dir', str(cache), '--watch']
        flags = subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP if os.name == 'nt' else 0
        env = {k: v for k, v in os.environ.items() if not k.startswith(('FINRUN_', 'DEEPSEEK_', 'OPENAI_'))}
        with (self.home / 'worker.log').open('ab') as log:
            proc = subprocess.Popen(command, cwd=ROOT, env=env, creationflags=flags,
                                    start_new_session=os.name != 'nt', stdin=subprocess.DEVNULL,
                                    stdout=log, stderr=log)
        for _ in range(100):
            if proc.poll() is not None:
                return self.state()
            if self.state() == 'ready' and self.read().get('pid') == proc.pid:
                return 'ready'
            time.sleep(.15)
        return self.state()

    def stop(self, timeout=45):
        state = self.state()
        if state == 'stopped':
            return True
        info = self.read()
        if info.get('binding') != self.binding or not info.get('instance'):
            return False
        self.stop_file.write_text(info['instance'], encoding='ascii')
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if self.state() == 'stopped':
                return True
            time.sleep(.2)
        return False

    @contextmanager
    def watch(self):
        self.home.mkdir(parents=True, exist_ok=True)
        with exclusive(self.lock) as free:
            if not free:
                raise SystemExit('A filing worker already owns this queue.')
            instance = secrets.token_hex(16)
            try:
                self.pulse(instance)
                yield instance
            finally:
                self.heartbeat.unlink(missing_ok=True)
