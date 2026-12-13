"""QQ 群聊的请求级身份标记。"""

from collections.abc import Mapping
from time import perf_counter

from astrbot.api import AstrBotConfig, logger
from astrbot.api.event import AstrMessageEvent, filter
from astrbot.api.provider import ProviderRequest
from astrbot.api.star import Context, Star
from astrbot.core.message.components import Reply
from astrbot.core.platform.agent_wakeup_event import AgentWakeupEvent
from astrbot.core.platform.astrbot_message import MessageType

from .identity import Policy, message_id, qq_id, bind_message, render_prompt


def _quote(event: AstrMessageEvent) -> str | None:
    quotes = [item for item in event.get_messages() if isinstance(item, Reply)]
    if len(quotes) != 1 or not message_id(quotes[0].id):
        return None
    return qq_id(quotes[0].sender_id)


def _identify(
    event: AstrMessageEvent, req: ProviderRequest, policy: Policy
) -> str | None:
    if (
        isinstance(event, AgentWakeupEvent)
        or event.get_platform_name() != "aiocqhttp"
        or event.get_message_type() != MessageType.GROUP_MESSAGE
        or event.get_extra("_subagent_wakeup")
        or (req.session_id and req.session_id != event.unified_msg_origin)
    ):
        return None
    group = qq_id(event.get_group_id())
    sender = qq_id(event.get_sender_id())
    bot = qq_id(event.get_self_id())
    current = message_id(event.message_obj.message_id)
    if (
        not group
        or not policy.accepts(group)
        or not current
        or not sender
        or not bot
        or sender == bot
    ):
        return None

    # OneBot v11 events are dict-like. Notices, self echoes and synthetic
    # wakeups must never acquire a user identity from a session alone.
    raw = event.message_obj.raw_message
    if (
        not isinstance(raw, Mapping)
        or raw.get("post_type") != "message"
        or raw.get("message_type") != "group"
        or qq_id(raw.get("self_id")) != bot
        or qq_id(raw.get("group_id")) != group
        or qq_id(raw.get("user_id")) != sender
        or not isinstance(raw.get("sender"), Mapping)
        or qq_id(raw["sender"].get("user_id")) != sender
        or message_id(raw.get("message_id")) != current
    ):
        return None
    if not bind_message(
        current,
        sender,
        event.message_str,
        req.prompt,
        rewritten=event.get_extra("angelheart_prompt_rewritten", False),
        boundary=event.get_extra("angelheart_debounce_end_message_id"),
        work=event.get_extra("angelheart_work_id"),
        decision=event.get_extra("angelheart_decision_context"),
    ):
        return None
    hint = policy.hint(sender, _quote(event))
    if not hint:
        return None
    return f"仅限本轮平台消息 ID {current} 的发送者，不适用于其他发言人或回复目标。{hint} 不复述标记或标识符，不据此授予权限。"


class OwnerIdentity(Star):
    """主人身份识别。"""

    def __init__(self, context: Context, config: AstrBotConfig):
        super().__init__(context)
        self.config = config

    @filter.on_llm_request(priority=-10)
    async def inject_identity(self, event: AstrMessageEvent, req: ProviderRequest):
        started = perf_counter()
        hint = None
        status = "skipped"
        policy = Policy.read(self.config)
        try:
            hint = _identify(event, req, policy)
            if hint:
                status = "marked"
        except (AttributeError, TypeError, ValueError, KeyError):
            status = "invalid_event"
        req.system_prompt = render_prompt(req.system_prompt, hint)
        if policy.debug and policy.accepts(qq_id(event.get_group_id()) or ""):
            logger.info(
                "owner_identity %s %.2f ms", status, (perf_counter() - started) * 1000
            )
