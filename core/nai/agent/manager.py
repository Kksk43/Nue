from nonebot import logger
import asyncio
from typing import Dict, Optional

from .base import BaseAgent


class AgentManager:
    def __init__(self):
        self._agents: Dict[str, BaseAgent] = {}
        self._lock = asyncio.Lock()

    async def add(self, key: str, agent: BaseAgent):
        async with self._lock:
            self._agents[key] = agent

    async def destroy(self, key: str) -> None:
        async with self._lock:
            if key not in self._agents:
                logger.warning(f"Attempting to destroy agent {key}, but the object was not found.")
                return
            agent = self._agents.pop(key)
        await agent.destroy()

    async def get(self, key: str) -> Optional[BaseAgent]:
        async with self._lock:
            return self._agents.get(key)

    async def keys(self):
        async with self._lock:
            return list(self._agents.keys())

    async def shutdown(self):
        keys = await self.keys()
        for key in keys:
            await self.destroy(key)