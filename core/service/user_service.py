from nonebot import logger
from ..models.user import User

from nonebot_plugin_orm import get_session
from sqlalchemy import select
from ..extensions import get_redis
from sqlalchemy.exc import IntegrityError


class UserService():
    @staticmethod
    async def add_user(openid: str):
        """Handle the binding of openid"""
        try:
            session = get_session()
            async with session.begin():
                user = await session.scalar(select(User).where(User.openid == openid))
                if user:
                    user.qqid = openid
                else:
                    session.add(User(openid=openid, qqid=openid))
        except IntegrityError as e:
            logger.warning(f"An error occurred while binding the user {openid}: {e}")
            return False

        return True

    @staticmethod
    async def build_from_dict(r_dic: dict) -> "User":
        if 'id' in r_dic and r_dic['id']:
            r_dic['id'] = int(r_dic['id'])

        return User(**r_dic)

    @staticmethod
    async def build_from_openid(
        openid: str,
    ) -> "User":
        r = await get_redis()
        user = await r.hgetall(f"user:{openid}")

        if user:
            return await UserService.build_from_dict(user)

        session = get_session()
        async with session:
            user = await session.scalar(select(User).where(User.openid == openid))
            if not user or not user.qqid:
                user = None
            else:
                await session.refresh(user)
                session.expunge(user)

        if user:
            await r.hset(f"user:{openid}", mapping={
                "id": user.id,
                "qqid": user.qqid
            })

        return user
