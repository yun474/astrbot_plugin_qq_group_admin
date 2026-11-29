"""违禁词累计次数与消息去重。按群与成员记录 24 小时内已处理的消息。"""

import sqlite3
import time
from contextlib import closing
from pathlib import Path


def record_hits(
    path: Path, group_umo: str, member: str, message_id: str, limits: dict[str, int]
) -> set[str]:
    """在同一事务内去重、累计并消费达到门槛的次数。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    due = set()
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("""
            CREATE TABLE IF NOT EXISTS keyword_hits (
                group_umo TEXT NOT NULL, member TEXT NOT NULL, action TEXT NOT NULL,
                message_id TEXT NOT NULL, seen_at INTEGER NOT NULL, pending INTEGER NOT NULL,
                PRIMARY KEY (group_umo, member, action, message_id)
            ) WITHOUT ROWID
        """)
        db.execute("CREATE INDEX IF NOT EXISTS hits_expiry ON keyword_hits(seen_at)")
        db.execute("""CREATE INDEX IF NOT EXISTS hits_pending
                      ON keyword_hits(group_umo, member, action) WHERE pending = 1""")
        now = int(time.time())
        db.execute("DELETE FROM keyword_hits WHERE seen_at <= ?", (now - 86400,))
        for action, limit in limits.items():
            scope = (group_umo, member, action)
            inserted = db.execute(
                """INSERT OR IGNORE INTO keyword_hits
                   (group_umo, member, action, message_id, seen_at, pending)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (*scope, message_id, now, int(action != "recall")),
            )
            if not inserted.rowcount:
                continue
            if action == "recall":
                # 撤回不参与累计，写入去重标记即可。
                due.add(action)
                continue
            count = db.execute(
                """SELECT COUNT(*) FROM keyword_hits
                   WHERE group_umo = ? AND member = ? AND action = ? AND pending = 1""",
                scope,
            ).fetchone()[0]
            if count >= limit:
                due.add(action)
                # 保留本轮的消息 ID 去重，使重复投递无法触发下一轮处罚。
                db.execute(
                    """UPDATE keyword_hits SET pending = 0
                       WHERE group_umo = ? AND member = ? AND action = ? AND pending = 1""",
                    scope,
                )
    return due
