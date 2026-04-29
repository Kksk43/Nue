from pydantic import BaseModel, Field
from typing import Type, Literal, ClassVar

from ..nai.tool.base import BaseTool, ToolResult


_NAME = "terminate"
_DESCRIPTION = """Terminate the interaction when the request is met OR if the assistant cannot proceed further with the task.
When you have finished all the tasks, call this tool to end the work."""


class TerminateParams(BaseModel):
    status: Literal["success", "failure"] = Field(description="The finish status of the interaction.")

class Terminate(BaseTool):
    name: str = _NAME
    description: str = _DESCRIPTION
    parameters: ClassVar[Type[TerminateParams]] = TerminateParams

    async def execute(self, status: str) -> ToolResult:
        """Finish the current execution"""
        return ToolResult.create(output=f"The interaction has been completed with status: {status}")


from ..nai.tool import nai_tool_registry
import nonebot
nb_driver = nonebot.get_driver()
@nb_driver.on_startup
async def startup():
    await nai_tool_registry.register(_NAME, Terminate)
