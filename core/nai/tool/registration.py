from typing import Union, Dict, Type, List
import asyncio

from .base import BaseTool
from ..config import PROJECT_ROOT

from nonebot import logger


class ToolRegistry:
    def __init__(self) -> None:
        self._tools: Dict[str, Type[BaseTool]] = {}
        self._lock = asyncio.Lock()

    async def register_batch(self, tools: Dict[str, Type[BaseTool]]) -> None:
        async with self._lock:
            for name, cls in tools.items():
                if name in self._tools:
                    raise ValueError(f"Tool '{name}' already exists.")
                self._tools[name] = cls

    async def register(self, name: str, tool_class: Type[BaseTool]) -> None:
        async with self._lock:
            if name in self._tools:
                raise ValueError(f"Tool '{name}' already exists.")
            self._tools[name] = tool_class

    async def unregister(self, name: str) -> None:
        async with self._lock:
            self._tools.pop(name, None)

    async def get(self, name: str) -> Type[BaseTool]:
        async with self._lock:
            if name not in self._tools:
                raise KeyError(f"Tool '{name}' not found.")
            return self._tools[name]

    async def has(self, name: str) -> bool:
        async with self._lock:
            return name in self._tools

    async def list_names(self) -> List[str]:
        async with self._lock:
            return list(self._tools.keys())


nai_tool_registry = ToolRegistry()
