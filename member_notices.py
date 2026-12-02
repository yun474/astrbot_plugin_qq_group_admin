"""自定义群消息共用的成员占位符和发送方式。"""

import asyncio
from html import escape

from astrbot.api import logger

from .api import QQGroupManageAPI
from .kick_notices import member_avatar


def render_member_notice(
    template: str,
    member_openid: str,
    *,
    can_at: bool = True,
    appid: str = "",
    markdown: bool = True,
) -> str:
    member = member_openid or "未知成员"
    avatar = ""
    if markdown and member_openid:
        if can_at:
            member = f'<qqbot-at-user id="{escape(member_openid)}" />'
        if appid and "{member_avatar}" in template:
            avatar = f"![头像 #100px #100px]({member_avatar(appid, member_openid)})"
    return template.replace("{member_at}", member).replace("{member_avatar}", avatar)


async def send_member_notice(
    api: QQGroupManageAPI,
    group: str,
    template: str,
    member: str,
    *,
    appid: str,
    can_at: bool = True,
    msg_id: str | None = None,
) -> None:
    content = render_member_notice(template, member, can_at=can_at, appid=appid)
    if not content.strip():
        return
    reply = {"msg_id": msg_id} if msg_id is not None else {}
    try:
        await asyncio.wait_for(api.send_group_markdown(group, content, **reply), 10)
    except Exception:
        logger.warning("群管自定义消息 Markdown 发送失败，降级为普通文本", exc_info=True)
        fallback = render_member_notice(template, member, markdown=False).strip()
        if fallback:
            await asyncio.wait_for(api.send_group_text(group, fallback, **reply), 10)
