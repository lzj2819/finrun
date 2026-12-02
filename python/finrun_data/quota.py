"""Process-safe storage admission; retained, pending and orphan files all count."""
from __future__ import annotations

from contextlib import contextmanager
import os
from pathlib import Path
import stat

from .errors import DataError


def secure_directory(directory: Path) -> None:
    """Create directories without traversing symlinks/reparse-point directories."""
    directory = directory.absolute()
    for component in [*reversed(directory.parents), directory]:
        try:
            info = component.lstat()
        except FileNotFoundError:
            try:
                component.mkdir(mode=0o700)
            except FileExistsError:
                pass
            info = component.lstat()
        if not stat.S_ISDIR(info.st_mode) or stat.S_ISLNK(info.st_mode) or getattr(info, 'st_file_attributes', 0) & 0x400:
            raise DataError('CACHE_INTEGRITY_FAILED', '存储目录不能包含链接或非目录对象')


class DirectoryQuota:
    def __init__(self, root: Path, limit: int):
        if limit <= 0:
            raise ValueError('quota must be positive')
        self.root, self.limit = root.absolute(), limit

    @contextmanager
    def locked(self):
        secure_directory(self.root)
        path = self.root / '.quota.lock'
        if path.exists() or path.is_symlink():
            info = path.lstat()
            if not stat.S_ISREG(info.st_mode) or stat.S_ISLNK(info.st_mode):
                raise DataError('CACHE_INTEGRITY_FAILED', '配额锁不能是链接')
        with path.open('a+b') as stream:
            # Windows supports locking a range beyond EOF. Do not initialize a
            # byte before taking the lock: a competing first opener could then
            # try to write through another process's already-held byte lock.
            stream.seek(0)
            if os.name == 'nt':
                import msvcrt
                msvcrt.locking(stream.fileno(), msvcrt.LK_LOCK, 1)
            else:
                import fcntl
                fcntl.flock(stream.fileno(), fcntl.LOCK_EX)
            try:
                if not os.path.samestat(os.fstat(stream.fileno()), path.lstat()) or path.is_symlink():
                    raise DataError('CACHE_INTEGRITY_FAILED', '配额锁身份发生变化')
                yield self
            finally:
                stream.seek(0)
                if os.name == 'nt':
                    msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    fcntl.flock(stream.fileno(), fcntl.LOCK_UN)

    def usage(self) -> int:
        total = 0
        for directory, dirs, files in os.walk(self.root, followlinks=False):
            for name in dirs + files:
                path = Path(directory) / name
                info = path.lstat()
                if stat.S_ISLNK(info.st_mode) or getattr(info, 'st_file_attributes', 0) & 0x400:
                    raise DataError('CACHE_INTEGRITY_FAILED', '缓存不能包含链接')
                if name in files:
                    if not stat.S_ISREG(info.st_mode):
                        raise DataError('CACHE_INTEGRITY_FAILED', '缓存不能包含特殊文件')
                    if path != self.root / '.quota.lock':
                        total += info.st_size
        return total

    def reserve(self, size: int) -> None:
        if size < 0 or size > self.limit - self.usage():
            raise DataError('HISTORY_CACHE_FULL', '历史缓存达到容量上限；旧版本保留，请人工处理')
