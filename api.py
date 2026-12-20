from __future__ import annotations

import secrets
from typing import Any
from urllib.parse import quote, urlencode

from aiohttp import ClientTimeout
from botpy.http import Route, _handle_response


class QQBotRoute(Route):
    """Route using the QQ OpenAPI domain introduced on 2026-08-10."""

    DOMAIN = "api.bot.qq.com"
    SANDBOX_DOMAIN = "sandbox.api.bot.qq.com"


class QQGroupManageAPI:
    def __init__(self, client: Any) -> None:
        self.client = client

    async def _request(
        self,
        method: str,
        path: str,
        *,
        payload: dict[str, Any] | None = None,
        query: dict[str, Any] | None = None,
    ) -> Any:
        if query:
            clean_query = {k: v for k, v in query.items() if v not in (None, "")}
            if clean_query:
                path = f"{path}?{urlencode(clean_query)}"
        route = QQBotRoute(method, path)
        kwargs = {"json": payload} if payload is not None else {}
        http = self.client.api._http
        await http.check_session()
        route.is_sandbox = http.is_sandbox
        # Reuse SDK authentication/session, but let transport errors propagate.
        # BotHttp.request swallows timeouts and retries connection resets, which
        # cannot safely establish whether a moderation action succeeded.
        async with http._session.request(
            method=route.method,
            url=route.url,
            headers=http._headers,
            timeout=ClientTimeout(total=http.timeout),
            **kwargs,
        ) as response:
            try:
                return await _handle_response(response)
            except Exception as exc:
                exc.http_status = response.status
                # SDK 异常会丢弃业务错误码，保留字段供管理指令给出具体提示。
                try:
                    data = await response.json()
                    exc.qq_code = data.get("code") if isinstance(data, dict) else None
                except Exception:
                    pass
                raise

    async def remove_members(self, group_openid: str, member_openids: list[str]) -> Any:
        """移出群成员，严格校验官方接口的数量限制。"""
        members = list(dict.fromkeys(member_openids))
        if not members or len(members) > 20 or any(not member for member in members):
            raise ValueError("每次移出成员数量应在 1 到 20 人之间")
        return await self._request(
            "POST",
            f"/v2/groups/{quote(group_openid, safe='')}/batch_remove_members",
            payload={"member_openids": members},
        )

    async def mute_member(
        self,
        group_openid: str,
        member_openid: str,
        *,
        op: str,
        mute_expire_at: str = "",
    ) -> Any:
        member = {"op": op, "member_openid": member_openid}
        if mute_expire_at:
            member["mute_expire_at"] = mute_expire_at
        group_id = quote(group_openid, safe="")
        return await self._request(
            "POST",
            f"/v2/groups/{group_id}/restrict_chat_setting",
            payload={"members": [member]},
        )

    async def get_bot_state(self, group_openid: str) -> Any:
        """查询当前机器人在指定群内的身份、消息设置与群主授权。"""
        group_id = quote(group_openid, safe="")
        return await self._request("GET", f"/v2/groups/{group_id}/bot_state")

    async def list_announcements(
        self, group_openid: str, *, cursor: str = "", limit: int = 10
    ) -> Any:
        """按游标读取群公告和入群须知，QQ 单页最多返回 50 条。"""
        group_id = quote(group_openid, safe="")
        return await self._request(
            "GET",
            f"/v2/groups/{group_id}/announces",
            query={"cursor": cursor, "limit": max(1, min(limit, 50))},
        )

    async def get_mute_status(self, group_openid: str) -> Any:
        group_id = quote(group_openid, safe="")
        return await self._request(
            "GET",
            f"/v2/groups/{group_id}/restrict_chat_setting",
        )

    async def recall_group_message(self, group_openid: str, message_id: str) -> Any:
        """Recall the current event's message; QQ enforces role and two-minute limit."""
        return await self._request(
            "DELETE",
            f"/v2/groups/{quote(group_openid, safe='')}/messages/{quote(message_id, safe='')}",
        )

    async def get_group_member_info(self, group_openid: str, member_openid: str) -> Any:
        group_id = quote(group_openid, safe="")
        member_id = quote(member_openid, safe="")
        return await self._request("GET", f"/v2/groups/{group_id}/members/{member_id}")

    async def list_join_requests(
        self,
        group_openid: str,
        *,
        cursor: str = "",
        limit: int = 20,
    ) -> Any:
        group_id = quote(group_openid, safe="")
        return await self._request(
            "GET",
            f"/v2/groups/{group_id}/join_request_list",
            query={"cursor": cursor, "limit": max(1, min(limit, 100))},
        )

    async def review_join_request(
        self,
        group_openid: str,
        member_openid: str,
        join_request_id: str,
        *,
        approve: bool,
        reject_reason: str = "",
    ) -> Any:
        group_id = quote(group_openid, safe="")
        member_id = quote(member_openid, safe="")
        payload: dict[str, Any] = {
            "op": "approve" if approve else "decline",
            "join_request_id": join_request_id,
        }
        if not approve and reject_reason:
            payload["reject_reason"] = reject_reason
        return await self._request(
            "POST",
            f"/v2/groups/{group_id}/approval_join_request/{member_id}",
            payload=payload,
        )

    async def acknowledge_interaction(self, interaction_id: str, code: int = 0) -> Any:
        """ACK: 0=accepted, 1=failed, 2=busy, 3=duplicate, 4=denied, 5=admin-only."""
        return await self._request(
            "PUT",
            f"/interactions/{quote(interaction_id, safe='')}",
            payload={"code": code},
        )

    async def send_group_text(
        self,
        group_openid: str,
        content: str,
        *,
        event_id: str = "",
        msg_id: str = "",
        keyboard: dict[str, Any] | None = None,
    ) -> Any:
        group_id = quote(group_openid, safe="")
        payload: dict[str, Any] = {
            "content": content,
            "msg_type": 0,
            "msg_seq": secrets.randbelow(9999) + 1,
        }
        if event_id:
            payload["event_id"] = event_id
        if msg_id:
            payload["msg_id"] = msg_id
        if keyboard:
            payload["keyboard"] = keyboard
        return await self._request(
            "POST",
            f"/v2/groups/{group_id}/messages",
            payload=payload,
        )

    async def send_group_markdown(
        self,
        group_openid: str,
        content: str,
        *,
        event_id: str = "",
        msg_id: str = "",
        keyboard: dict[str, Any] | None = None,
    ) -> Any:
        group_id = quote(group_openid, safe="")
        payload: dict[str, Any] = {
            "msg_type": 2,
            "markdown": {"content": content},
            "msg_seq": secrets.randbelow(9999) + 1,
        }
        if event_id:
            payload["event_id"] = event_id
        if msg_id:
            payload["msg_id"] = msg_id
        if keyboard:
            payload["keyboard"] = keyboard
        return await self._request(
            "POST",
            f"/v2/groups/{group_id}/messages",
            payload=payload,
        )
