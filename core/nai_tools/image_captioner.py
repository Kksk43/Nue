from pydantic import BaseModel, Field
from typing import Type, List, ClassVar

import json
from nonebot import logger

from ..utils.image_captioner_utils import ImageCaptioner as CaptionUtils
from ..nai.tool.base import BaseTool, ToolResult


_NAME = "image_captioner"
_DESCRIPTION = """A tool for providing a detailed description of the content of the picture"""


class ImageCaptionerParams(BaseModel):
    image_paths: List[str] = Field(description="List of file paths for the images that need to describe the content")

class ImageCaptioner(BaseTool):
    name: str = _NAME
    description: str = _DESCRIPTION
    parameters: ClassVar[Type[ImageCaptionerParams]] = ImageCaptionerParams
    captioner: CaptionUtils = Field(default_factory=CaptionUtils, description="Image caption utils that use Vision-Language LLM.")

    async def execute(
        self,
        image_paths: List[str]
    ) -> ToolResult:
        result = await self.captioner(image_paths)
        return ToolResult.create(output=json.dumps(result, indent=2, ensure_ascii=False))


from ..nai.tool import nai_tool_registry
import nonebot
nb_driver = nonebot.get_driver()
@nb_driver.on_startup
async def startup():
    await nai_tool_registry.register(_NAME, ImageCaptioner)
