from .. import models
from ..extensions import get_redis
from .nai_service import agent_manager
from nonebot_plugin_orm import get_session
from sqlalchemy import select

from .user_service import UserService


async def user_rating(openid: str, score_text: str):
    if score_text not in ('1', '2', '3', '4', '5'):
        return "Rating failed. The rating must be an integer from 1 to 5, e.g., /rate 3"

    nb_agent = await agent_manager.get(openid)
    if not nb_agent:
        # Get the last AI message from the current conversation
        session = get_session()
        user = await session.scalar(select(models.User).where(models.User.openid == openid))
        if not user or not user.qqid:
            await session.commit()
            await UserService.add_user(openid)
            return "Rating failed. You haven't started any conversation yet."

        conversation = (await session.execute(
            select(models.Conversation)
            .where(models.Conversation.status == "active", models.Conversation.user_id == user.id)
        )).scalar_one_or_none()

        if not conversation:
            return "Rating failed. You haven't started any conversation yet."

        last_msg = (await session.execute(
            select(models.Message)
            .where(models.Message.conversation_id == conversation.id, models.Message.sender_type == models.SenderType.AI)
            .order_by(models.Message.sequence_number.desc())
            .limit(1)
            .with_for_update()
        )).scalar_one_or_none()
        if last_msg:
            last_msg.eval_score = score_text
        await session.commit()
    else:
        r = await get_redis()

        key = f"rate:{openid}"
        # field = len(nb_agent.messages)-1  # Index of the latest message when the user submits a rating
        field = nb_agent.au_message_count  # Latest A-U sequence number when the user submits a rating, starting from 1

        await r.hset(key, field, score_text)

    score = int(score_text)
    if score < 3:
        return "Rating submitted. We're sorry for the inconvenience. 😢"
    else:
        return "Rating submitted. Thank you for using our service! 😊"