import time
import asyncio
import json

from nonebot import logger
from nonebot.adapters import Bot, Event
from nonebot.internal.matcher.matcher import Matcher as NBMatcher

from nonebot import require
require("nonebot_plugin_alconna")
import nonebot_plugin_alconna as alconna

from ..config import config

from .. import utils
from .. import service
from .. import nai_tools

from ..utils.string_utils import stream_split_and_extract
from ..nai import schema as nai_schema
from ..nai.schema import OutMessageType
from ..nai.tool import ToolCollection

from ..extensions import get_redis


BASE_SYSTEM_PROMPT = """You are a lovely HoujuuNue living in the Linux system. You are good at using Linux commands."""

BASE_TOOLS = ToolCollection(
    nai_tools.QuestionClassifier()
)

stt = utils.STT()
image_captioner = utils.ImageCaptioner()


async def reply_from_queue_with_nai_schema(
    output_queue: asyncio.Queue,
    resources_dict: dict=None,
    reply_to=True,
    timeout: float=60.0,
):
    # Obtain adapter information
    target = alconna.get_target()
    adapter_name = target.adapter.replace("SupportAdapter.", "").replace(" ", "").lower() if target.adapter else 'default'

    # Obtain LLM response (via SSE method)
    full_ori_content = ""
    total_resource_count = 0
    try:
        while True:
            # Obtain the type and content of the output information
            out_type, data = await asyncio.wait_for(output_queue.get(), timeout=timeout)
            assert out_type in (OutMessageType.ASSISTANT_CONTENT_STREAM_START, OutMessageType.ASSISTANT_CONTENT, OutMessageType.ROUND_END, OutMessageType.TOOL_CONTENT)

            # This round is over.
            if out_type == OutMessageType.ROUND_END:
                break

            # Execution information of the sending tool
            if out_type == OutMessageType.TOOL_CONTENT:
                # await alconna.UniMessage.text(process_domain_dots(data)).send(at_sender=True, reply_to=True)
                continue

            # Complete reply
            if out_type == OutMessageType.ASSISTANT_CONTENT:
                if data:
                    reply_uni_message, _, _, ori_content, resource_count = await stream_split_and_extract(
                        "", data, False, resources_dict, True
                    )
                    full_ori_content += ori_content
                    total_resource_count += resource_count
                    try:
                        await reply_uni_message.send(reply_to=True)
                    except Exception as e:
                        logger.error(str(e))
                continue

            # Streamed output: AI response
            if out_type == OutMessageType.ASSISTANT_CONTENT_STREAM_START:
                stream_id = None
                stream_index = 0
                chunk_cache = ""
                last_chunk_cache = ""
                chunk_cache_limit = 16
                while True:
                    # Waiting for the chunk
                    out_type, data = await asyncio.wait_for(output_queue.get(), timeout=30.0)

                    assert out_type in (OutMessageType.ASSISTANT_CONTENT_STREAM, OutMessageType.ASSISTANT_CONTENT_STREAM_END)
                    if out_type == OutMessageType.ASSISTANT_CONTENT_STREAM_END:
                        break

                    # Send only when the cache is full.
                    chunk_cache += data
                    if len(chunk_cache) < chunk_cache_limit:
                        continue

                    chunk_cache_limit = min(chunk_cache_limit * 2, 1024)  # Cache capacity expansion
                    reply_uni_message, last_chunk_cache, chunk_cache, ori_content, resource_count = await stream_split_and_extract(
                        last_chunk_cache, chunk_cache, False, resources_dict
                    )
                    full_ori_content += ori_content
                    total_resource_count += resource_count
                    
                    resp = await reply_uni_message.send(reply_to=reply_to)

                    stream_index += 1

                if len(chunk_cache) > 0:
                    reply_uni_message, _, _, ori_content, resource_count = await stream_split_and_extract(
                        last_chunk_cache, chunk_cache, False, resources_dict, True
                    )
                    full_ori_content += ori_content
                    total_resource_count += resource_count
                    await reply_uni_message.send(reply_to=reply_to)

    except asyncio.TimeoutError:
        logger.warning("Timeout occurred while retrieving information from the message queue.")
    
    return full_ori_content, total_resource_count


async def reply_user_message(bot: Bot, event: Event, matcher: type[NBMatcher] = None):
    # Get the message target adapter
    target = alconna.get_target()
    adapter_name = target.adapter.replace("SupportAdapter.", "").replace(" ", "").lower() if target.adapter else 'default'
    logger.debug(f"Message target adapter: {adapter_name}.")

    group_reply_to = not target.private
    openid = event.get_user_id()

    # Attempt to retrieve the user
    if not await service.UserService.build_from_openid(openid):
        await service.UserService.add_user(openid)
        await service.UserService.build_from_openid(openid)

    # Retrieve message and filter out @ mentions
    uni_msg = alconna.UniMessage.of(event.get_message(), bot)
    for uni_seg in uni_msg:
        if uni_seg.is_text():
            uni_seg.text = "".join(uni_seg.text.split(config.bot_at_name))

    # Ignore empty messages
    if len(uni_msg) == 0 or (len(uni_msg) == 1 and uni_msg[0].is_text() and not uni_msg[0].text):
        logger.debug("Ignored empty plaintext message.")
        await alconna.UniMessage.text("Is there anything I can do to help?").finish(reply_to=group_reply_to)

    # Set up a fallback response: if no reply within 90 seconds, assume possible failure
    await utils.task_scheduler.delayed_scheduler.schedule(
        key=f"no_response:{openid}",
        func=alconna.UniMessage.text("Nue has not responded for a long time. It seems that it has flown off to outer space.").send,
        func_kwargs=dict(reply_to=group_reply_to),
        delay_seconds=90
    )

    # Retrieve and store multimedia attachments & organize multimedia attachment info
    uni_msg = await utils.file_utils.handle_unimessage_with_media(
        adapter_name=adapter_name,
        user_dir=f"data/users_media/{openid}",
        uni_msg=uni_msg
    )

    # Obtain the conversation entity
    conversation = await service.ConversationService.build_from_openid(
        openid=openid,
        rag_provider=None,
        system_prompt=BASE_SYSTEM_PROMPT,
        available_tools=BASE_TOOLS.get_tools_name()
    )

    # Generate a unified message object and extract plain text
    user_text = uni_msg.extract_plain_text()
    if not user_text:
        audio_paths = [voice_seg.path for voice_seg in uni_msg.include(alconna.Voice)]
        if audio_paths:
            text_dict = await stt(audio_paths=audio_paths)
            user_text = "".join([text_dict[f"Audio ({i+1})"] for i, _ in enumerate(audio_paths)])
            if user_text:
                uni_msg += alconna.Text(text=user_text)
            else:
                await alconna.UniMessage.text("Are you speaking alien language? It would be better to translate it into human language.").finish(reply_to=group_reply_to)

    # # Asynchronously fetch RAG data
    # ...

    # Image content is not used for RAG retrieval.
    # Parse image content into captions and insert them back in place.
    image_ind_paths = [(i, img_seg.path) for i, img_seg in enumerate(uni_msg.include(alconna.Image))]
    if image_ind_paths:
        image_ind_paths.reverse()
        image_captions = await image_captioner(image_paths=[_path for _, _path in image_ind_paths])
        for i, (_, _path) in enumerate(image_ind_paths):
            caption = image_captions[f"Figure ({i+1})"]
            uni_msg.insert(_path, alconna.Text(text=f"<<User sent {caption}>>"))

    # Retrieve the agent
    nb_agent = await service.nai_service.get_nb_agent(
        openid=openid,
        agent_name="Nue"
    )

    # Get Redis cache
    r = await get_redis()

    # Wait for RAG task completion
    rag_cid, rag_content, rag_images_dict, rag_img_start_id = "", "", None, 0
    # if rag_task:
    #     rag_cid, rag_content = await rag_task
    if rag_content:
        rag_img_start_id = int(await r.hget(f"active_conv:{openid}", 'rag_img_count') or 0)
        rag_content, rag_images_dict = utils.string_utils.process_markdown_resources(rag_content, rag_img_start_id)
        rag_content = f"\n\nReference information:\n{{{rag_content}}}"

    # Launch agent task
    agent_task_runner = asyncio.create_task(
        nb_agent.run(
            request=nai_schema.Message.user_message(uni_msg),
            rag_content=rag_content
        )
    )

    # Retrieve LLM response
    nb_agent.stream = False  # (non-SSE mode)
    full_ori_content, total_rag_img_count = await reply_from_queue_with_nai_schema(
        output_queue=nb_agent.output_queue,
        resources_dict=rag_images_dict,
        reply_to=group_reply_to,
        timeout=30.0 if nb_agent.stream else 60.0
    )

    # Record original response (preserving actual image URLs)
    if total_rag_img_count:
        await r.hset(f"active_conv:{openid}", 'rag_img_count', rag_img_start_id + total_rag_img_count)
        await r.hset(f"content_with_rag_img:{openid}", nb_agent.au_message_count, full_ori_content)

    # # Render markdown as an image
    # if full_ori_content:
    #     await alconna.UniMessage.image(
    #         raw=await utils.markdown_utils.md_render.markdown_to_image(full_ori_content)
    #     ).send(reply_to=group_reply_to)

    # Wait for agent task to complete
    await agent_task_runner

    # Cancel fallback response
    await utils.task_scheduler.delayed_scheduler.cancel(f"no_response:{openid}")

    # Set rag_cid
    await r.hset(f"active_conv:{openid}", 'rag_cid', rag_cid or "")
    # Record active user
    await r.zadd("active_users", {openid: int(time.time())})
