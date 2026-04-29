from pydantic import BaseModel, Field
from typing import Type, List, ClassVar

import json
from nonebot import logger

from ..utils.stt_utils import STT
from ..nai.tool.base import BaseTool, ToolResult


_NAME = "stt"
_DESCRIPTION = """A tool for converting audio to text"""


class STTParams(BaseModel):
    audio_paths: List[str] = Field(description="List of file paths to audio files that need to be transcribed")

class STT(BaseTool):
    name: str = _NAME
    description: str = _DESCRIPTION
    parameters: ClassVar[Type[STTParams]] = STTParams
    stt: STT = Field(default_factory=STT, description="STT that use Audio-Language LLM.")

    async def execute(
        self,
        audio_paths: List[str]
    ) -> ToolResult:
        result = await self.stt(audio_paths)
        return ToolResult.create(output=json.dumps(result, indent=2, ensure_ascii=False))


from ..nai.tool import nai_tool_registry
import nonebot
nb_driver = nonebot.get_driver()
@nb_driver.on_startup
async def startup():
    await nai_tool_registry.register(_NAME, STT)
