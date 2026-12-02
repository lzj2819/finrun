"""Inventory run states for the checkpoint_ready expand/contract decision.

Read-only. Connects with a DSN and prints per-status counts plus recent
checkpoint_ready writes, so Phase 3 (row migration + CHECK removal) can be
decided on data rather than assumption:

  python scripts/audit_run_states.py "postgres://user:pass@127.0.0.1:5432/db"
"""
from __future__ import annotations

import sys

import psycopg


QUERIES = {
    "status_counts": "SELECT status, count(*) FROM app.runs GROUP BY status ORDER BY status",
    "checkpoint_ready_recent": "SELECT count(*) FROM app.runs WHERE status='checkpoint_ready' AND created_at > now() - interval '30 days'",
    "checkpoint_ready_by_contract": "SELECT input_contract, count(*) FROM app.runs WHERE status='checkpoint_ready' GROUP BY input_contract",
}


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if len(sys.argv) != 2:
        print(__doc__)
        return 2
    with psycopg.connect(sys.argv[1]) as conn:
        for label, query in QUERIES.items():
            print(f"== {label} ==")
            rows = conn.execute(query).fetchall()
            if not rows:
                print("(none)")
            for row in rows:
                print("  ", " · ".join(str(value) for value in row))
    print(
        "\n判读：checkpoint_ready_recent > 0 说明仍有旧 S3 非 Agent 模式在写该状态，"
        "Phase 3（迁旧行并从 CHECK 移除）不可执行；为 0 且 by_contract 仅剩历史行时，"
        "可在确认旧演示模式退役后执行迁移。"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
