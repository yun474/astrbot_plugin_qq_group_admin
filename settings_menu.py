"""群内分类菜单，导航和设置统一使用蓝字指令。"""

import re
from urllib.parse import quote

WORD_LISTS = {
    "进群白词": "join_whitelist_words",
    "进群黑词": "join_blacklist_words",
    "违禁词": "mute_keywords",
    "踢人词": "kick_keywords",
}
PAGES = {
    "成员管理": "禁言与踢出，进退群通知",
    "入群管理": "入群黑白词，验证",
    "发言管理": "违禁词管理",
    "管理权限": "可使用插件的权限范围",
    "AI 工具": "各种LLM工具",
}
# 已发送到群里的旧菜单仍可打开对应分类。
PAGE_ALIASES = {
    "入群审批": "入群管理",
    "进群验证": "入群管理",
    "通知设置": "成员管理",
    "群信息与权限": "管理权限",
    "LLM工具": "AI 工具",
    "AI工具": "AI 工具",
}
RULE_PAGES = ("规则设置", "词表", "处罚次数", "验证规则")
KEYWORD_VALUES = {
    "进群匹配模式": "join_keyword_match_mode",
    "白黑词优先级": "join_keyword_priority",
    "禁言触发次数": "keyword_mute_threshold",
    "踢出触发次数": "keyword_kick_threshold",
    "违禁词时长": "keyword_mute_duration",
    "验证模式": "verify_mode",
    "验证失败处理": "verify_fail_action",
    "验证超时处理": "verify_timeout_action",
    "验证失败时长": "verify_fail_mute_duration",
    "验证答错次数": "verify_max_failures",
    "验证限时": "verify_timeout_minutes",
}


def escape(text: str) -> str:
    return re.sub(r"([\\`*_{}\[\]()#+.!|<>~-])", r"\\\1", text).replace("\n", " ")


def link(label: str, command: str) -> str:
    return f"[{label}](mqqapi://aio/inlinecmd?command={quote(command, safe='')}&enter=false&reply=false)"


def rule_page_for(name: str) -> str:
    if name in WORD_LISTS or name in {"进群匹配模式", "白黑词优先级"}:
        return "词表"
    if KEYWORD_VALUES[name].startswith("verify_"):
        return "验证规则"
    return "处罚次数"


def rule_summary(page: str, setting) -> str:
    if page == "词表":
        lines = []
        for name, key in WORD_LISTS.items():
            words = setting(key, [])
            lines.append(
                link(f"{name}（{len(words)} 条）", f"群管功能 {name} 查看")
                + "　"
                + link("添加", f"群管功能 {name} 添加 ")
            )
        for name, first, second in (
            ("进群匹配模式", "包含匹配", "正则匹配"),
            ("白黑词优先级", "黑词优先", "白词优先"),
        ):
            current = setting(KEYWORD_VALUES[name], first)
            other = second if current == first else first
            lines.append(f"{name}　" + link(current, f"群管功能 {name} 设置 {other}"))
    elif page == "处罚次数":
        lines = [
            f"{name}　"
            + link(
                str(setting(KEYWORD_VALUES[name], default)), f"群管功能 {name} 设置 "
            )
            for name, default in (
                ("禁言触发次数", 1),
                ("踢出触发次数", 1),
                ("违禁词时长", "10分"),
            )
        ]
        lines.append("同群同成员按最近 24 小时累计。")
    else:
        mode = setting("verify_mode", "算术题")
        other = "自定义问题" if mode == "算术题" else "算术题"
        lines = ["验证题型　" + link(mode, f"群管功能 验证模式 设置 {other}")]
        for name, default in (
            ("验证答错次数", 3),
            ("验证失败时长", "1天"),
            ("验证限时", 10),
        ):
            lines.append(
                f"{name}　"
                + link(
                    str(setting(KEYWORD_VALUES[name], default)),
                    f"群管功能 {name} 设置 ",
                )
            )
        for name, options, default in (
            ("验证失败处理", ("禁言", "移出群聊"), "禁言"),
            (
                "验证超时处理",
                ("不处理", "提醒一次", "按失败禁言", "移出群聊"),
                "按失败禁言",
            ),
        ):
            current = setting(KEYWORD_VALUES[name], default)
            lines.append(f"{name}　{escape(current)}")
            lines.append(
                " · ".join(
                    link(option, f"群管功能 {name} 设置 {option}") for option in options
                )
            )
    return "  \n".join(lines)


def word_page(name: str, words: list[str], page: int) -> str:
    pages = max(1, (len(words) + 9) // 10)
    if not 1 <= page <= pages:
        raise ValueError(f"页码应在 1 到 {pages} 之间")
    lines = [f"## {name}（{len(words)} 条，第 {page}/{pages} 页）", ""]
    for word in words[(page - 1) * 10 : page * 10]:
        lines.append(
            f"- {escape(word)} · " + link("删除", f"群管功能 {name} 删除 {word}")
        )
    if not words:
        lines.append("（暂无词条）")
    if page > 1:
        lines.append(link("上一页", f"群管功能 {name} 查看 {page - 1}"))
    if page < pages:
        lines.append(link("下一页", f"群管功能 {name} 查看 {page + 1}"))
    lines.append(link("添加词条", f"群管功能 {name} 添加 "))
    lines.append(link("清空词表", f"群管功能 {name} 清空 确认"))
    lines.append(link("返回词表", "群管帮助 词表"))
    lines.append(link("返回规则设置", "群管帮助 规则设置"))
    return "  \n".join(lines)
