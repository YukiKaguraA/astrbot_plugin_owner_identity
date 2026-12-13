"""Optional integration with Angel Heart 2.6.5 and an isolated AstrBot SQLite store."""

import asyncio
import json
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from astrbot.core import db_helper, sp
from astrbot.core.agent.runners.tool_loop_agent_runner import ToolLoopAgentRunner
from astrbot.core.conversation_mgr import ConversationManager
from astrbot.core.message.components import At
from astrbot.core.provider.entities import ProviderRequest
from astrbot.core.star.star_handler import star_handlers_registry
from test_request import BOT, CONFIG, GROUP, OTHER, OWNER, event
from astrbot_plugin_owner_identity.main import OwnerIdentity


@pytest.mark.asyncio
async def test_final_context_and_storage(tmp_path):
    angel = pytest.importorskip("astrbot_plugin_angel_heart.main")
    ctx = MagicMock()
    ctx.persona_manager = ctx.conversation_manager = None
    ctx.get_config.return_value = {}
    ctx.get_provider_by_id.return_value = NS(text_chat=AsyncMock())
    identity = OwnerIdentity(ctx, CONFIG.copy())
    cfg = {
        "timing": {
            "waiting_time": 5,
            "secretary_debounce_time": 3,
            "observation_timeout": 90,
        },
        "access_control": {
            "whitelist_enabled": True,
            "chat_ids": [GROUP],
            "group_chat_enhancement": True,
        },
        "wake_interaction": {
            "force_reply_when_summoned": True,
            "alias": "DemoBot",
            "enter_on_mention_only": True,
        },
    }
    with patch.object(angel.StarTools, "get_data_dir", return_value=tmp_path):
        plugin = angel.AngelHeartPlugin(ctx, cfg)
    plugin.front_desk._ensure_minimum_context = AsyncMock()
    db = plugin.angel_context.debounce_manager
    db._assistant_delay = db._accelerate_delay = lambda _: 0.01
    order = [
        h.handler_name
        for h in star_handlers_registry._handlers
        if h.handler_name
        in (
            "delegate_prompt_rewriting",
            "inject_oneshot_decision_on_llm_request",
            "inject_identity",
        )
    ]
    assert (
        order.index("delegate_prompt_rewriting")
        < order.index("inject_oneshot_decision_on_llm_request")
        < order.index("inject_identity")
    )
    await db_helper.initialize()
    await sp.initialize()
    manager = ConversationManager(db_helper)
    try:
        for idx, who in enumerate([OWNER, OTHER, OWNER]):
            ev = event(
                sender=who,
                mid=str(idx + 41),
                text="普通问题" + str(idx),
                quote=OWNER if idx == 1 else None,
            )
            ev.is_at_or_wake_command = True
            ev.message_obj.message.insert(0, At(qq=BOT, name="DemoBot"))
            await asyncio.wait_for(plugin.smart_reply_handler(ev), 3)
            assert not ev.is_stopped()
            req = ProviderRequest(
                prompt=ev.message_str,
                system_prompt="Persona",
                session_id=ev.unified_msg_origin,
            )
            await plugin.delegate_prompt_rewriting(ev, req)
            await plugin.inject_oneshot_decision_on_llm_request(ev, req)
            req.system_prompt += "\nTTS"
            await identity.inject_identity(ev, req)
            await identity.inject_identity(ev, req)
            assert req.system_prompt.count("<owner_identity>") == 1
            assert ("公开称呼「Demo」" in req.system_prompt) == (who == OWNER)
            assert "Persona" in req.system_prompt and "TTS" in req.system_prompt
            runner = ToolLoopAgentRunner()
            await runner.reset(
                NS(provider_config={}), req, NS(), MagicMock(), MagicMock()
            )
            assert runner.run_context.messages[0].role == "system"
            assert "<owner_identity>" in runner.run_context.messages[0].content
            snapshot = runner._context_response().data["messages"]
            assert "<owner_identity>" not in json.dumps(snapshot)
            cid = await manager.new_conversation(
                ev.unified_msg_origin, content=snapshot
            )
            saved = await manager.get_conversation(ev.unified_msg_origin, cid)
            assert saved and saved.history
            restored = json.dumps(json.loads(saved.history), ensure_ascii=False)
            assert "普通问题" + str(idx) in restored
            assert (
                "<owner_identity>" not in restored
                and "公开称呼「Demo」" not in restored
            )
            ev.set_result(ev.plain_result("收到"))
            await plugin.handle_message_sent(ev)
            # Model a new mention eight seconds later, outside the five-second rest.
            db._assistant_rest_until[ev.unified_msg_origin] -= 8
        assert ctx.get_provider_by_id.return_value.text_chat.await_count == 0
    finally:
        await plugin.terminate()
        await db_helper.engine.dispose()
