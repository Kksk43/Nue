import nonebot
from nonebot import logger
from nonebot_plugin_orm import get_session
from nonebot_plugin_apscheduler import scheduler
nb_driver = nonebot.get_driver()

from ..extensions import get_redis

from sqlalchemy.orm import selectinload
from sqlalchemy import select, update
from typing import List, Optional, Dict
import asyncio
import time
import json

from .. import models
from .. import utils
from .conversation_service import ConversationService

from ..nai.agent import NBAgent, AgentManager
from ..nai.tool import ToolCollection, nai_tool_registry
from ..nai import schema as nai_schema
agent_manager = AgentManager()


async def get_messages_from_db(conversation_id: int) -> List[nai_schema.Message]:
    result = []

    # Use selectinload to avoid Cartesian product
    stmt = select(models.Conversation).where(
        models.Conversation.id == conversation_id
    ).options(
        selectinload(models.Conversation.messages).options(
            selectinload(models.Message.message_content),
            selectinload(models.Message.function_calls)
        )
    )

    session = get_session()  # Only query, not commit
    async with session:
        exec_result = await session.execute(stmt)
        conversation = exec_result.scalars().first()

    if not conversation:
        return result

    # Sort the messages by sequence_number
    rag_img_start_id = 0
    for message in sorted(conversation.messages, key=lambda m: m.sequence_number):
        _role = nai_schema.Role.USER if message.sender_type == models.SenderType.USER else nai_schema.Role.ASSISTANT
        _content = [nai_schema.Segment.from_dict(seg_dict) for seg_dict in message.message_content.content] if message.message_content else None

        # Replace the link of the rag image
        if _role == nai_schema.Role.ASSISTANT and _content:
            for i, _seg in enumerate(_content):
                if not isinstance(_seg, nai_schema.Text):
                    continue

                _new_text, _tmp_dict = utils.string_utils.process_markdown_resources(_seg.text, rag_img_start_id)
                _content[i] = nai_schema.Text(text=_new_text)
                rag_img_start_id += len(_tmp_dict)

        nai_message = nai_schema.Message(
            role=_role,
            content=_content
        )

        # Handle the tool_calls of the assistant
        if nai_message.role == nai_schema.Role.ASSISTANT and message.function_calls:
            nai_message.tool_calls = [
                nai_schema.ToolCall(
                    id=call.tool_call_id,
                    type="function",
                    function=nai_schema.Function(
                        name=call.name,
                        arguments=call.arguments
                    )
                )
                for call in message.function_calls
            ]

        result.append(nai_message)

        # Immediately add the "tool" message
        for function_call in message.function_calls:
            nai_message = nai_schema.Message(
                role=nai_schema.Role.TOOL,
                content=[nai_schema.Segment.from_dict(seg_dict) for seg_dict in function_call.content],
                name=function_call.name,
                tool_call_id=function_call.tool_call_id
            )

            result.append(nai_message)

    return result


async def get_nb_agent(
    openid: str,
    agent_name: str = "Nue"
) -> NBAgent:
    nb_agent: NBAgent = await agent_manager.get(openid)
    queue = nb_agent.output_queue if nb_agent else asyncio.Queue()
    if not nb_agent:
        conversation = await ConversationService.build_from_openid(openid)

        if not conversation:
            return None

        nb_agent = NBAgent(
            name=agent_name,
            system_prompt=conversation.system_prompt or "",
            available_tools=(
                ToolCollection(*[
                    (await nai_tool_registry.get(tool_name))()
                    for tool_name in conversation.available_tools
                ])
            ),
            output_queue=queue
        )
        if conversation.id:
            nb_agent.messages = await get_messages_from_db(conversation.id)

        r = await get_redis()
        await r.set(f"{openid}_msg_ct", nb_agent.au_message_mark)
        await r.hset(f"active_conv:{openid}", mapping={
            "llm_provider": nb_agent.llm.model,
            "llm_cid": hex(int(time.time() * 1000))[2:],
        })

        await agent_manager.add(openid, nb_agent)

    return nb_agent



async def messages_to_entities(
    sender_id: str,
    conversation_id: str,
    sequence_number_start: int,
    nai_messages: List[nai_schema.Message],
    content_dict_raw: Dict[str, str]=None,
) -> List[models.Message]:
    """
    Parse a message from a dict data.

    Args:
        conversation_id: The conversation_id that Message objs related to
        sequence_number_start: The sequence_number of the first Message
        sender_id: The user type Meesage's sender_id
        nai_messages: Messages from nai

    Returns:
        Message object
    """
    message_entities = []
    message_content_entities = []
    function_call_entities = []
    tool_call_ind = -1
    sequence_number = sequence_number_start - 1
    latest_assistant_message: nai_schema.Message = None
    for nai_message in nai_messages:
        if nai_message.role == nai_schema.Role.USER:
            sequence_number += 1

            message_conent_entity = models.MessageContent(
                message_id=sequence_number,
                content=[seg.model_dump(mode='json') for seg in nai_message.content]
            )
            message_content_entities.append(message_conent_entity)

            message_entity = models.Message(
                conversation_id=conversation_id,
                sequence_number=sequence_number,
                sender_type=models.SenderType.USER,
                sender_id=sender_id
            )
            message_entities.append(message_entity)

        elif nai_message.role == nai_schema.Role.ASSISTANT:
            tool_call_ind = -1
            sequence_number += 1
            latest_assistant_message = nai_message
            sequence_number_str = str(sequence_number)

            if nai_message.content:
                _content = None
                if content_dict_raw and sequence_number_str in content_dict_raw:
                    _content = [nai_schema.Text(text=content_dict_raw.pop(sequence_number_str)).model_dump(mode='json')]
                else:
                    _content = [seg.model_dump(mode='json') for seg in nai_message.content]
                message_conent_entity = models.MessageContent(
                    message_id=sequence_number,
                    content=_content
                )
                message_content_entities.append(message_conent_entity)

            message_entity = models.Message(
                conversation_id=conversation_id,
                sequence_number=sequence_number,
                sender_type=models.SenderType.AI,
            )
            message_entities.append(message_entity)

        elif nai_message.role == nai_schema.Role.TOOL:
            tool_call_ind += 1

            function_call_entity = models.FunctionCall(
                message_id=sequence_number,
                tool_call_id=nai_message.tool_call_id,
                name=nai_message.name,
                arguments=latest_assistant_message.tool_calls[tool_call_ind].function.arguments,
                content=[seg.model_dump(mode='json') for seg in nai_message.content],
            )
            function_call_entities.append(function_call_entity)

    return message_entities, message_content_entities, function_call_entities


async def put_messages_to_db(
    conversation: models.Conversation,
    nai_messages: List[nai_schema.Message],
    content_dict_raw: Dict[str, str] = None,
):
    try:
        session = get_session()
        async with session:
            # Retrieve the last Message of the current Conversation
            last_msg = (await session.execute(
                select(models.Message)
                .where(models.Message.conversation_id == conversation.id)
                .order_by(models.Message.sequence_number.desc())
                .limit(1)
                .with_for_update()
            )).scalar_one_or_none()

            # Convert to a continuous list of messages
            sequence_number_start = last_msg.sequence_number + 1 if last_msg else 1
            messages, message_segments, function_calls = await messages_to_entities(
                conversation_id=conversation.id,
                sequence_number_start=sequence_number_start,
                sender_id=conversation.user_id,
                nai_messages=nai_messages,
                content_dict_raw=content_dict_raw,
            )

            # Refresh Message IDs
            session.add_all(messages)
            await session.flush()

            # Refresh associated message_id fields
            for mf in message_segments + function_calls:
                mf.message_id = messages[mf.message_id - sequence_number_start].id

            # Commit changes
            session.add_all(message_segments + function_calls)
            await session.commit()

    except Exception as e:
        logger.error(f"An exception occurred while storing to the database: {e}")


async def put_rates_by_seq_num(nai_messages: List[nai_schema.Message], conversation_id: int, rate_dict: dict):
    if not nai_messages or not rate_dict:
        return False

    session = get_session()
    try:
        for seq_num, eval_score_str in rate_dict.items():
            seq_num = int(seq_num)
            eval_score = int(eval_score_str)

            stmt = (
                update(models.Message)
                .where(
                    models.Message.conversation_id == conversation_id,
                    models.Message.sequence_number == seq_num
                )
                .values(eval_score=eval_score)
            )
            await session.execute(stmt)

        await session.commit()
        return True
    except Exception as e:
        await session.rollback()
        logger.error(f"Failed to update eval_score: {e}")
        return False
    finally:
        await session.close()


async def save_conversation_and_messages(
    openid: str,
    **conversation_params
) -> bool:
    """
    Save conversation records and their messages to the database.

    Args:
        openid: The user's openid
    """
    # Write conversation metadata to the database
    conversation = await ConversationService.put_with_openid(openid, **conversation_params)
    if not conversation:  # Conversation does not exist
        return False

    # Retrieve the nb_agent associated with the user
    nb_agent: NBAgent = await agent_manager.get(openid)
    # No messages available to retrieve
    if not nb_agent or not nb_agent.messages:
        return False

    r = await get_redis()
    key_msg_ct = f"{openid}_msg_ct"
    last_msg_ct = int(await r.get(key_msg_ct) or 0)
    # current_msg_ct = len(nb_agent.messages)
    current_msg_ct = nb_agent.au_message_mark
    if current_msg_ct <= last_msg_ct:
        # Ratings are not considered as the latest messages but need to be written promptly
        rate_dict_raw = await r.hgetall(f"rate:{openid}")
        if not rate_dict_raw:  # No unrecorded ratings
            return False  # No new messages

        await put_rates_by_seq_num(nb_agent.messages, conversation.id, rate_dict_raw)
        await r.delete(f"rate:{openid}")
        return False  # No new messages

    # Write messages to the database
    content_dict_raw = await r.hgetall(f"content_with_rag_img:{openid}")
    await r.set(key_msg_ct, current_msg_ct)
    await put_messages_to_db(
        conversation=conversation,
        nai_messages=nb_agent.memory.get_range_messages(last_msg_ct, current_msg_ct),
        content_dict_raw=content_dict_raw,
    )
    if content_dict_raw:
        await r.hset(f"content_with_rag_img:{openid}", mapping=content_dict_raw)
    else:
        await r.delete(f"content_with_rag_img:{openid}")

    return True


async def auto_save_conversations():
    r = await get_redis()

    # Clean up records older than 3 hours
    three_hours_ago = int(time.time()) - 10800
    removed_openids = await r.zrangebyscore("active_users", 0, three_hours_ago, withscores=False)
    await r.zremrangebyscore("active_users", 0, three_hours_ago)
    for openid in removed_openids:
        await agent_manager.destroy(openid)
        await r.delete(f"active_conv:{openid}")
        await r.delete(f"{openid}_last_save_time")
        await r.delete(f"{openid}_msg_ct")
        await r.delete(f"rate:{openid}")
        await r.delete(f"content_with_rag_img:{openid}")

    # Get all recently active users
    cutoff = int(time.time()) - 3600  # Active within the last hour
    openids = await r.zrangebyscore("active_users", cutoff, "+inf")

    for openid in openids:
        openid = openid.decode() if isinstance(openid, bytes) else openid

        key_last_time = f"{openid}_last_save_time"
        last_save_time = float(await r.get(key_last_time) or 0)
        now = time.time()

        # Skip users who are uninitialized or were saved recently (within the last 5 minutes)
        if now - last_save_time <= 300:
            continue

        # Execute save logic
        if not await save_conversation_and_messages(openid):
            continue

        # Update timestamp (message count is updated inside the save function)
        await r.set(key_last_time, now)


async def clear_conversation(    
    openid: str,
):
    await save_conversation_and_messages(
        openid,
        status="ended"
    )
    await agent_manager.destroy(openid)
    r = await get_redis()
    await r.delete(f"active_conv:{openid}")
    await r.delete(f"{openid}_msg_ct")
    await r.delete(f"rate:{openid}")
    await r.delete(f"content_with_rag_img:{openid}")


@nb_driver.on_shutdown
async def shutdown_save() -> None:
    """
    Save all conversation records when the program is closed.
    """
    r = await get_redis()
    openids = await r.zrangebyscore("active_users", 0, "+inf")
    for openid in openids:
        openid = openid.decode() if isinstance(openid, bytes) else openid
        if not await save_conversation_and_messages(openid):
            continue
        await r.set(f"{openid}_last_save_time", time.time())
