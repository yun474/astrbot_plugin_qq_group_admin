"""手动自检的 QQ Markdown 排版，只展示本次查询结果。"""

from datetime import datetime, timedelta, timezone
from typing import Any

from .settings_menu import link

GREEN = "#17966A"
ORANGE = "#D47A15"
RED = "#DC4854"
GRAY = "#808794"
TITLE = "## 🛡️ 群管自检"
NAVIGATION = link("重新自检", "群管自检") + "　·　" + link("返回群管功能", "群管功能")


def _color(label: str, color: str) -> str:
    # 仅将预定义的状态词放入公式，避免接口原文被解析为 LaTeX 或蓝字指令。
    return rf"$\textcolor{{{color}}}{{\text{{{label}}}}}$"


UNKNOWN = _color("未知", GRAY)


def _switch(value: Any, on: str, off: str) -> str:
    if value is True:
        return _color(on, GREEN)
    if value is False:
        return _color(off, RED)
    return UNKNOWN


def self_check_error(
    message: str = "", *, code: Any = None, status: int | None = None
) -> str:
    if str(code) == "11253":
        message = (
            "机器人未开通群内状态查询接口，请联系 QQ 平台运营申请白名单（11253）。"
        )
    elif status == 429:
        message = "查询过于频繁，请稍后重试。"
    elif not message:
        message = "暂时无法获取本群状态，请稍后重试。"
    return f"{TITLE}\n\n**查询失败**\n\n> {message}\n\n{NAVIGATION}"


def format_self_check(state: Any) -> str:
    if not isinstance(state, dict) or not state:
        return self_check_error("QQ 未返回有效的群内状态，请稍后重试。")
    if state.get("code") not in (None, 0, "0"):
        return self_check_error(code=state["code"])

    role = {
        "admin": _color("管理员", GREEN),
        "owner": _color("群主", GREEN),
        "member": _color("普通成员", ORANGE),
    }.get(str(state.get("member_role")), UNKNOWN)
    scope = {
        "all": _color("全部消息", GREEN),
        "only_mention": _color("仅艾特", ORANGE),
        "mention_and_context": _color("艾特及上下文", ORANGE),
    }.get(str(state.get("recv_msg_setting")), UNKNOWN)
    proactive = _switch(state.get("allow_proactive_msg"), "已开启", "已关闭")

    # 群主授权按权限名匹配，不依赖数组顺序。缺失字段与明确拒绝分开展示。
    items = state.get("admin_permissions")
    permissions = {}
    if isinstance(items, list):
        for item in items:
            if isinstance(item, dict) and isinstance(item.get("permission"), str):
                permissions[item["permission"]] = item.get("group_authorized")
    rows = []
    for key, label in (
        ("remove_member", "移除群内成员"),
        ("recall_others_message", "撤回他人消息"),
        ("at_all_members", "艾特全体成员"),
    ):
        value = _switch(permissions.get(key), "已授权", "未授权")
        rows.append(f"{label}　{value}")

    identity = f"**机器人信息**  \n群内身份　{role}"
    joined = state.get("joined_at")
    if isinstance(joined, str):
        try:
            date = datetime.fromisoformat(joined)
            if date.tzinfo is not None:
                day = date.astimezone(timezone(timedelta(hours=8)))
                identity += f"  \n入群日期　{day:%Y-%m-%d}"
        except (ValueError, OverflowError):
            pass

    sections = [
        TITLE,
        identity,
        f"**消息能力**  \n接收范围　{scope}  \n主动消息　{proactive}",
        "**群主授权**  \n" + "  \n".join(rows),
    ]
    if state.get("member_role") == "member":
        sections.append("> 机器人是普通成员，使用群管理操作需先设为管理员。")
    elif state.get("recv_msg_setting") in ("only_mention", "mention_and_context"):
        sections.append("> 当前无法接收全部发言，可能漏掉违禁词或文字验证答案。")
    sections.extend(("***", NAVIGATION))
    return "\n\n".join(sections)
