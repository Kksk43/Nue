from nonebot import logger
from ..models.conversation import Conversation

import json
from nonebot_plugin_orm import get_session
from sqlalchemy import select
from ..extensions import get_redis
from .user_service import UserService


class ConversationService():
    @staticmethod
    async def build_from_dict(r_dic: dict) -> "Conversation":
        for field in ('id', 'user_id'):
            if field in r_dic and r_dic[field]:
                r_dic[field] = int(r_dic[field])
        for field in ("rag_provider", "rag_cid", "system_prompt"):
            if field in r_dic:
                r_dic[field] = r_dic[field] or None

        if 'available_tools' in r_dic and r_dic['available_tools'] and isinstance(r_dic["available_tools"], str):
            r_dic['available_tools'] = json.loads(r_dic["available_tools"])

        return Conversation(**r_dic)

    @staticmethod
    async def build_from_openid(
        openid: str,
        **default
    ) -> "Conversation":
        r = await get_redis()
        conversation = await r.hgetall(f"active_conv:{openid}")

        if conversation:
            conversation = await ConversationService.build_from_dict(conversation)

        else:
            user = await UserService.build_from_openid(openid)
            if not user:
                return None

            session = get_session()
            async with session:
                conversation = (await session.execute(
                    select(Conversation)
                    .where(Conversation.status == "active", Conversation.user_id == user.id)
                )).scalar_one_or_none()
                if conversation:
                    await session.refresh(conversation)
                    session.expunge(conversation)

            if conversation:
                await r.hset(f"active_conv:{openid}", mapping={
                    "id": conversation.id,
                    "user_id": conversation.user_id,
                    "llm_provider": conversation.llm_provider,
                    "llm_cid": conversation.llm_cid,
                    "rag_provider": conversation.rag_provider or "",
                    "rag_cid": conversation.rag_cid or "",
                    "rag_img_count": conversation.rag_img_count or 0,
                    "system_prompt": conversation.system_prompt or "",
                    "available_tools": json.dumps(conversation.available_tools)
                })
            elif default:
                for field in ("rag_provider", "rag_cid", "system_prompt"):
                    if field in default:
                        default[field] = default[field] or ""

                if 'available_tools' in default and not isinstance(default["available_tools"], str):
                    default['available_tools'] = json.dumps(default["available_tools"] or [])

                default = {
                    "user_id": user.id,
                    "llm_provider": "Unknown",
                    "llm_cid": "Unknown",
                    "rag_img_count": 0,
                    "available_tools": "[]",
                    **default
                }
                await r.hset(f"active_conv:{openid}", mapping=default)
                conversation = await ConversationService.build_from_dict(default)

        return conversation

    @staticmethod
    async def put_with_openid(
        openid: str,
        allow_create=False,
        **kwargs
    ) -> "Conversation":
        """
        Save conversation metadata to the database.

        Args:
            openid: The user's openid.
            allow_create: If True, allows creating a new conversation using default configuration and kwargs when one doesn't already exist.
            kwargs: Additional fields to override in the conversation.
        """

        try:
            conversation = (await ConversationService.build_from_openid(openid, kwargs)) if allow_create else (await ConversationService.build_from_openid(openid))
            if not conversation:
                return None

            r = await get_redis()
            conv_dic = await r.hgetall(f"active_conv:{openid}")
            if kwargs and not allow_create:
                for field in ("rag_provider", "rag_cid", "system_prompt"):
                    if field in kwargs:
                        kwargs[field] = kwargs[field] or None

                if 'available_tools' in kwargs and not isinstance(kwargs["available_tools"], str):
                    kwargs['available_tools'] = json.dumps(kwargs["available_tools"] or [])

                await r.hset(f"active_conv:{openid}", mapping=kwargs)
                conv_dic.update(kwargs)
                conversation = await ConversationService.build_from_dict(conv_dic)

            session = get_session()
            async with session:
                merged_conversation = await session.merge(conversation)
                await session.flush()
                conversation.id = merged_conversation.id
                await session.commit()

            # Update Redis record
            if conv_dic:
                if "id" not in conv_dic or conv_dic["id"]:
                    await r.hset(f"active_conv:{openid}", "id", conversation.id)
            else:
                logger.error("Failed to update the Redis record. The dictionary `conv_dic` is None.")
            return conversation

        except Exception as e:
            logger.error(f"An exception occurred while saving conversation metadata for {openid} to the database: {e}")
            return None
