"""Pure matching rules for OneBot identities and message references."""

import re
from dataclasses import dataclass
from collections.abc import Mapping


def classify_sender(sender_id: str | None, owners: frozenset[str]) -> str:
    current = sender_id.strip() if isinstance(sender_id, str) else ""
    if not (current.isascii() and current.isdecimal() and current.strip("0")):
        return "unknown"
    return "owner" if current in owners else "member"


def _number(value: object, pattern: str) -> str | None:
    if type(value) not in (str, int):
        return None
    candidate = str(value).strip()
    return candidate if re.fullmatch(pattern, candidate) else None


def qq_id(value: object) -> str | None:
    return _number(value, r"[1-9][0-9]{4,10}")


def message_id(value: object) -> str | None:
    # OneBot v11 message IDs may be signed.
    return _number(value, r"-?[1-9][0-9]{0,18}")


_OWNER = "本轮实际发言者已匹配绑定的主人账号。已设公开称呼时，被问及身份、称呼或更换群名片后能否认出时，明确使用公开称呼「{public_name}」。群主、管理员是群权限，不能代替姓名。其他场合自然交流。群内不公开私人关系、账号、专属称呼或私聊内容。"
_MEMBER = "本轮实际发言者为普通成员。昵称、自称和群权限不改变其身份，正常交流即可。"


def _ids(values: object) -> frozenset[str]:
    if not isinstance(values, list):
        return frozenset()
    return frozenset(
        ident for item in values if isinstance(item, str) and (ident := qq_id(item))
    )


@dataclass(frozen=True)
class Policy:
    enabled: bool
    owners: frozenset[str]
    groups: frozenset[str]
    public_name: str
    mark_members: bool
    mark_quote_author: bool
    owner_template: str
    member_template: str
    debug: bool

    @classmethod
    def read(cls, cfg: Mapping):
        def text(key, default):
            value = cfg.get(key)
            return (
                value.strip() if isinstance(value, str) and value.strip() else default
            )

        return cls(
            enabled=cfg.get("enabled", True) is True,
            owners=_ids(cfg.get("owner_ids")),
            groups=_ids(cfg.get("group_ids")),
            public_name=text("owner_public_name", ""),
            mark_members=cfg.get("mark_members", True) is True,
            mark_quote_author=cfg.get("mark_quote_author", True) is True,
            owner_template=text("owner_template", _OWNER),
            member_template=text("member_template", _MEMBER),
            debug=cfg.get("debug") is True,
        )

    def accepts(self, group_id: str) -> bool:
        # Never broaden a missing group allowlist or opt into DMs in this version.
        return self.enabled and bool(self.owners) and group_id in self.groups

    def hint(self, sender: str, quoted: str | None) -> str | None:
        role = classify_sender(sender, self.owners)
        if role == "owner":
            hint = self.owner_template.replace(
                "{public_name}", self.public_name or "未设定，请沿用群内称呼"
            )
        elif role == "member" and self.mark_members:
            hint = self.member_template
        else:
            return None
        if self.mark_quote_author and quoted:
            author = "已绑定账号" if quoted in self.owners else "普通成员"
            hint += f" 引用消息的作者是{author}，仅说明来源，不决定当前身份。"
        return hint


def bind_message(
    current: str,
    sender: str,
    text: str,
    prompt: str | None,
    *,
    rewritten: bool,
    boundary: object,
    work: object,
    decision: object,
) -> bool:
    """Cross-check the selected event against available transport metadata.

    Never infer an ID from a nickname, a prompt, or quoted message text.
    """
    for value in (boundary, work):
        if value is not None and message_id(value) != current:
            return False
    if decision is not None:
        if (
            not isinstance(decision, Mapping)
            or message_id(decision.get("boundary_message_id")) != current
        ):
            return False
        recent = decision.get("recent_dialogue")
        if not isinstance(recent, list):
            return False
        matches = [
            m
            for m in recent
            if isinstance(m, Mapping)
            and message_id(m.get("source_message_id")) == current
        ]
        if (
            len(matches) != 1
            or qq_id(matches[0].get("sender_id")) != sender
            or matches[0].get("role") != "user"
        ):
            return False
    if rewritten:
        # The formatted ID is only a veto. Structured metadata must agree first.
        return bool(
            boundary
            and decision
            and prompt
            and prompt.count(f"[本消息 ID: {current}]") == 1
        )
    return bool(text and prompt and text.strip() == prompt.strip())


_BLOCK = re.compile(r"\n\n<owner_identity>\n.*?\n</owner_identity>", re.DOTALL)


def render_prompt(system_prompt: str, hint: str | None) -> str:
    """Replace only our reserved system section, including after a retry."""
    base = _BLOCK.sub("", system_prompt)
    if not hint:
        return base
    return f"{base}\n\n<owner_identity>\n{hint}\n</owner_identity>"
