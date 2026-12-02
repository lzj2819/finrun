"""Local isolated run journal; production ownership remains a Go responsibility.

OS locks serialize processes. Every reservation is fsynced before its effect.
Journal records are immutable and chained. There is no rollback-to-checkpoint API.
"""
from __future__ import annotations

from contextlib import contextmanager
import copy
import json
import os
from pathlib import Path

from .evidence_research_experimental import canonical, digest, ResearchError


class RunStore:
    def __init__(self, directory):
        self.directory = Path(directory)

    @contextmanager
    def locked(self, lock_name="run.lock"):
        if lock_name not in {"run.lock", "dispatch.lock"}:
            raise ResearchError("INVALID_LOCK")
        with (self.directory / lock_name).open("a+b") as handle:
            if handle.tell() == 0:
                handle.write(b"0"); handle.flush()
            handle.seek(0)
            try:
                if os.name == "nt":
                    import msvcrt
                    msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                raise ResearchError("RUN_BUSY") from None
            try:
                yield self
            finally:
                handle.seek(0)
                if os.name == "nt":
                    msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    fcntl.flock(handle, fcntl.LOCK_UN)

    def create(self, manifest, initial_state):
        self.directory.mkdir(parents=True, exist_ok=False)
        (self.directory / "events").mkdir()
        with (self.directory / "manifest.json").open("xb") as stream:
            stream.write(canonical(manifest)); stream.flush(); os.fsync(stream.fileno())
        with self.locked():
            return self.append(initial_state, "created")

    def manifest(self):
        return json.loads((self.directory / "manifest.json").read_text(encoding="utf8"))

    def records(self):
        previous, records = None, []
        for sequence, path in enumerate(sorted((self.directory / "events").glob("*.json"))):
            if path.name != f"{sequence:06}.json":
                raise ResearchError("JOURNAL_GAP")
            record = json.loads(path.read_text(encoding="utf8"))
            body = {key: value for key, value in record.items() if key != "sha256"}
            if (record["sha256"] != digest(body) or record["previous"] != previous or
                    record["manifest_sha256"] != digest(self.manifest()) or record["sequence"] != sequence):
                raise ResearchError("JOURNAL_INTEGRITY_FAILED")
            if records:
                old, new = records[-1]["state"]["ledger"], record["state"]["ledger"]
                if any(new[key] < old[key] for key in ("sends", "tools", "searches", "reads", "active_seconds")):
                    raise ResearchError("LEDGER_ROLLBACK")
            records.append(record); previous = record["sha256"]
        anchor_path = self.directory / "anchor.json"
        if records:
            if not anchor_path.is_file():
                raise ResearchError("JOURNAL_ANCHOR_MISSING")
            anchor = json.loads(anchor_path.read_text(encoding="utf8"))
            if anchor != {"sequence": len(records)-1, "sha256": records[-1]["sha256"]}:
                raise ResearchError("JOURNAL_TRUNCATED_OR_UNCOMMITTED")
        return records

    def load(self):
        records = self.records()
        if not records:
            raise ResearchError("EMPTY_JOURNAL")
        return copy.deepcopy(records[-1]["state"])

    def append(self, state, event):
        records = self.records()
        if records and any(state["ledger"][key] < records[-1]["state"]["ledger"][key]
                           for key in ("sends", "tools", "searches", "reads", "active_seconds")):
            raise ResearchError("LEDGER_ROLLBACK")
        sequence = len(records)
        record = {"sequence": sequence, "previous": records[-1]["sha256"] if records else None,
                  "manifest_sha256": digest(self.manifest()), "event": event, "state": copy.deepcopy(state)}
        record["sha256"] = digest(record)
        path = self.directory / "events" / f"{sequence:06}.json"
        raw = canonical(record)
        if len(raw) + sum(p.stat().st_size for p in path.parent.glob("*.json")) > 64 * 1024 * 1024:
            raise ResearchError("JOURNAL_CAPACITY_EXCEEDED")
        with path.open("xb") as stream:
            stream.write(raw); stream.flush(); os.fsync(stream.fileno())
        anchor = self.directory / "anchor.next"
        with anchor.open("wb") as stream:
            stream.write(canonical({"sequence": sequence, "sha256": record["sha256"]}))
            stream.flush(); os.fsync(stream.fileno())
        os.replace(anchor, self.directory / "anchor.json")
        return copy.deepcopy(state)
