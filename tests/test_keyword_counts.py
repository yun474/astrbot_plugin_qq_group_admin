"""关键词计次、分群隔离和处罚顺序的回归测试。"""

import asyncio
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, patch

from astrbot_plugin_qq_group_admin.keyword_counts import record_hits
import test_kick_menu


class KeywordThresholdTests(IsolatedAsyncioTestCase):
    setUp = test_kick_menu.KickMenuTests.setUp
    event = test_kick_menu.KickMenuTests.event

    async def hit(self, message_id, text="广告"):
        event = self.event(text=text, role="member")
        event.message_obj.message_id = message_id
        await self.plugin.keyword_mute(event)
        return event

    async def test_three_mutes_five_kicks_with_recall_on_every_hit(self):
        self.settings.update(
            mute_keywords=["广告", "广告广告"],
            kick_keywords=["广告"],
            enable_keyword_recall=True,
            enable_keyword_kick=True,
            keyword_mute_threshold=3,
            keyword_kick_threshold=5,
            keyword_mute_notice="已禁言",
        )
        self.api.recall_group_message = AsyncMock()
        for index in range(1, 6):
            event = await self.hit(str(index), "广告广告")
            self.assertTrue(event.is_stopped())
            self.assertEqual(self.api.recall_group_message.await_count, index)
            self.assertEqual(self.api.mute_member.await_count, int(index >= 3))
            self.assertEqual(self.api.remove_members.await_count, int(index == 5))
        self.api.send_group_markdown.assert_awaited_once_with("g", "已禁言", msg_id="3")

    async def test_mute_notice_renders_count_duration_and_keyword(self):
        self.settings.update(
            mute_keywords=["  ", "加群", "广告"],
            keyword_mute_threshold=2,
            keyword_mute_duration="1小时2分",
            keyword_mute_notice="违规 {count} 次，禁言 {duration}，命中「{keyword}」",
        )
        await self.hit("1", "发广告")
        self.api.send_group_markdown.assert_not_awaited()
        await self.hit("2", "收费广告")
        self.api.send_group_markdown.assert_awaited_once_with(
            "g", "违规 2 次，禁言 1小时2分钟，命中「广告」", msg_id="2"
        )

    def test_format_duration_skips_zero_units(self):
        from astrbot_plugin_qq_group_admin.durations import format_duration

        for seconds, expected in (
            (30, "30秒"),
            (600, "10分钟"),
            (3720, "1小时2分钟"),
            (93784, "1天2小时3分钟4秒"),
            (0, "0秒"),
        ):
            self.assertEqual(format_duration(seconds), expected)

    async def test_simultaneous_thresholds_prioritize_kick_and_ignore_replays(self):
        self.settings.update(
            mute_keywords=["广告"],
            kick_keywords=["广告"],
            enable_keyword_kick=True,
            keyword_mute_threshold=2,
            keyword_kick_threshold=2,
        )
        await asyncio.gather(*(self.hit("first") for _ in range(4)))
        self.api.remove_members.assert_not_awaited()
        await asyncio.gather(*(self.hit("second") for _ in range(4)))
        self.api.remove_members.assert_awaited_once()
        self.api.mute_member.assert_not_awaited()

    async def test_separate_lists_and_only_active_rules_count(self):
        self.settings.update(
            mute_keywords=["广告"],
            kick_keywords=["推广"],
            enable_keyword_kick=False,
            keyword_mute_threshold=2,
            keyword_kick_threshold=2,
        )
        await self.hit("disabled", "推广")
        self.settings["enable_keyword_kick"] = True
        await self.hit("one")
        await self.hit("two", "推广")
        self.api.remove_members.assert_not_awaited()
        self.api.mute_member.assert_not_awaited()
        await self.hit("three")
        self.api.mute_member.assert_awaited_once()
        await self.hit("four", "推广")
        self.api.remove_members.assert_awaited_once()

    async def test_storage_failure_and_missing_id_do_not_trigger_counted_action(self):
        self.settings.update(
            mute_keywords=["广告"], enable_keyword_recall=True, keyword_mute_threshold=3
        )
        self.api.recall_group_message = AsyncMock()
        with patch(
            "astrbot_plugin_qq_group_admin.main.record_hits", side_effect=OSError()
        ) as write:
            self.assertTrue((await self.hit("")).is_stopped())
            write.assert_not_called()
            self.assertTrue((await self.hit("id")).is_stopped())
        self.api.mute_member.assert_not_awaited()
        self.api.recall_group_message.assert_awaited_once_with("g", "id")

    async def test_default_actions_and_notices_run_once_for_concurrent_replays(self):
        self.settings.update(
            enable_keyword_recall=True,
            keyword_mute_notice="已禁言",
            keyword_recall_notice="已撤回",
        )
        self.api.recall_group_message = AsyncMock()
        await asyncio.gather(*(self.hit("one", "违禁") for _ in range(4)))
        await self.hit("one", "违禁")
        self.api.mute_member.assert_awaited_once()
        self.api.recall_group_message.assert_awaited_once_with("g", "one")
        self.api.send_group_markdown.assert_awaited_once_with(
            "g", "已禁言", msg_id="one"
        )

    def test_record_scope_rolling_expiry_and_next_round(self):
        path = self.plugin.storage.path.with_name("keyword_hits.sqlite3")

        def record(group, member, message):
            return record_hits(path, group, member, message, {"mute": 2})

        with patch("astrbot_plugin_qq_group_admin.keyword_counts.time.time") as clock:
            clock.return_value = 100000
            self.assertEqual(record("a:GroupMessage:g", "m", "first"), set())
            self.assertEqual(record("b:GroupMessage:g", "m", "first"), set())
            self.assertEqual(record("a:GroupMessage:h", "m", "first"), set())
            self.assertEqual(record("a:GroupMessage:g", "other", "first"), set())
            clock.return_value += 86400
            self.assertEqual(record("a:GroupMessage:g", "m", "second"), set())
            self.assertEqual(record("a:GroupMessage:g", "m", "third"), {"mute"})
            self.assertEqual(record("a:GroupMessage:g", "m", "third"), set())
            self.assertEqual(record("a:GroupMessage:g", "m", "fourth"), set())
            self.assertEqual(record("a:GroupMessage:g", "m", "fifth"), {"mute"})
