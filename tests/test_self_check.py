"""群管自检的接口、排版、权限边界与异常返回。"""

import unittest
from copy import deepcopy
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock

import test_keywords
from astrbot_plugin_qq_group_admin.api import QQGroupManageAPI
from astrbot_plugin_qq_group_admin.self_check import format_self_check
from http_fakes import make_http


class SelfCheckTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        test_keywords.KeywordTests.setUp(self)
        self.api.get_bot_state = AsyncMock()

    async def check(self, event):
        results = [r async for r in self.plugin.group_self_check(event)]
        self.assertEqual(len(results), 1)
        return results[0].chain[0].text

    async def test_get_bot_state_uses_escaped_group_and_preserves_qq_code(self):
        for status in (200, 403):
            data = (
                {"member_role": "admin"}
                if status == 200
                else {"code": 11253, "message": "denied"}
            )
            http = make_http(status=status, data=data)
            api = QQGroupManageAPI(NS(api=NS(_http=http)))
            if status == 200:
                self.assertEqual(await api.get_bot_state("g/a"), data)
            else:
                with self.assertRaises(RuntimeError) as caught:
                    await api.get_bot_state("g/a")
                self.assertEqual(caught.exception.qq_code, 11253)
            request = http._session.request.call_args.kwargs
            self.assertEqual(request["method"], "GET")
            self.assertEqual(
                request["url"], "https://api.bot.qq.com/v2/groups/g%2Fa/bot_state"
            )
            self.assertNotIn("json", request)

    async def test_only_authorized_group_checks_reach_qq(self):
        event = test_keywords.KeywordTests.event("群管自检")
        self.assertIn("没有本群群管权限", await self.check(event))
        event.role = "admin"
        self.plugin.config["enabled_group_umos"] = ["p:GroupMessage:other"]
        self.assertIn("仅支持", await self.check(event))
        for kwargs in ({"group": ""}, {"platform": "aiocqhttp", "group": "other"}):
            event = test_keywords.KeywordTests.event("群管自检", **kwargs)
            event.role = "admin"
            self.assertIn("仅支持", await self.check(event))
        self.api.get_bot_state.assert_not_awaited()

    async def test_webhook_query_is_read_only_and_refreshes(self):
        event = test_keywords.KeywordTests.event(
            "群管自检", platform="qq_official_webhook"
        )
        self.plugin.storage.add_group_admin("g", "member")
        before = deepcopy(self.plugin.config)
        self.api.get_bot_state.side_effect = [
            {
                "member_role": "admin",
                "member_openid": "private-id",
                "joined_at": "2026-12-14T19:00:00Z",
                "recv_msg_setting": "only_mention",
                "allow_proactive_msg": False,
                "admin_permissions": [
                    {"permission": "at_all_members", "group_authorized": False},
                    {"permission": "remove_member", "group_authorized": True},
                    {"permission": "recall_others_message", "group_authorized": True},
                ],
            },
            {"member_role": "member", "recv_msg_setting": "all"},
        ]
        text = await self.check(event)
        self.assertIn(r"$\textcolor{#17966A}{\text{管理员}}$", text)
        self.assertIn("2026-12-15", text)
        self.assertIn("仅艾特", text)
        self.assertIn("已关闭", text)
        self.assertRegex(text, r"移除群内成员.*已授权")
        self.assertRegex(text, r"撤回他人消息.*已授权")
        self.assertRegex(text, r"艾特全体成员.*未授权")
        self.assertNotIn("private-id", text)
        self.assertIn("[重新自检]", text)
        self.assertIn("[返回群管功能]", text)
        refreshed = await self.check(event)
        self.assertIn("普通成员", refreshed)
        self.assertNotIn("已授权", refreshed)
        self.assertEqual(self.api.get_bot_state.await_count, 2)
        self.assertEqual(self.plugin.config, before)
        self.api.mute_member.assert_not_called()
        self.api.review_join_request.assert_not_called()

    def test_incomplete_state_is_not_denial(self):
        text = format_self_check(
            {
                "joined_at": "bad-date",
                "recv_msg_setting": "mention_and_context",
                "allow_proactive_msg": "false",
                "member_role": "unexpected-markup",
                "admin_permissions": [None, {"permission": "remove_member"}],
            }
        )
        self.assertIn("艾特及上下文", text)
        self.assertEqual(text.count("未知"), 5)
        self.assertNotIn("未授权", text)
        self.assertNotIn("已关闭", text)
        self.assertNotIn("unexpected-markup", text)
        self.assertNotIn("bad-date", text)

    async def test_errors_are_actionable_and_do_not_expose_raw_responses(self):
        event = test_keywords.KeywordTests.event("群管自检")
        event.role = "admin"
        denied = RuntimeError("private-id")
        denied.qq_code = 11253
        limited = RuntimeError("private-id")
        limited.http_status = 429
        for response, expected in (
            (denied, "白名单"),
            (limited, "频繁"),
            (TimeoutError(), "超时"),
            (RuntimeError("private-id"), "稍后重试"),
            ({"code": 11253, "message": "private-id"}, "白名单"),
            ([], "未返回有效"),
        ):
            self.api.get_bot_state.side_effect = [response]
            text = await self.check(event)
            self.assertIn(expected, text)
            self.assertNotIn("private-id", text)
