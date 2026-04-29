from ..nai.agent.base import BaseAgent
from ..nai.tool.base import ToolResult
from ..nai import schema
from ..nai.schema import (
    ROLE_TYPE, AgentState, Memory, Message, Segment, Image, Role,
    ToolCall, TOOL_CHOICE_TYPE, ToolChoice, OutMessageType
)
from ..nai.sandbox.client import SANDBOX_CLIENT

from nonebot import logger


class NBAgent(BaseAgent):
    """NBAgent class for handling tool/function calls in nonebot"""

    async def step(self) -> str:
        """Execute a single step: think and act."""
        should_act = await self.think()
        logger.debug(f"should_act:{should_act}")
        if not should_act or not self.tool_calls:
            logger.info("No tool calls were observed. Adjust to the FINISHED status.")
            self.state = AgentState.FINISHED  # or idel for user's next prompt
            return "Thinking complete - no action needed"
        return await self.act()

    async def thinking_flow(self):
        has_new_image = any(isinstance(seg, schema.Image) for seg in self.messages[-1].content)
        ori_model = self.llm.model
        self.llm.model = "qwen3-vl-plus" if has_new_image else ori_model

        kwargs = {}
        if self.llm.model == "qwen3-max":
            kwargs.update(dict(
                extra_body={
                    "enable_thinking": False,
                    "enable_search": False
                }
            ))

        messages = self.messages
        system_prompt = self.system_prompt + (self.rag_prompt or '')

        response: Message = await self.llm.ask(
            messages=messages,
            system_msgs=(
                [Message.system_message(system_prompt)]
                if system_prompt
                else None
            ),
            tools=self.available_tools.to_params() if self.available_tools else None,
            tool_choice=self.tool_choices,
            stream=self.stream,
            output_queue=self.output_queue,
            alternative_models=["qwen3-max"],
            **kwargs
        )

        self.llm.model = ori_model
        return response
