from abc import ABC, abstractmethod
from contextlib import asynccontextmanager
from typing import List, Optional, Any, Union
import asyncio
import json

from pydantic import BaseModel, Field, model_validator

from ..exceptions import TokenLimitExceeded
from ..tool.base import ToolResult
from ..tool.collection import ToolCollection
from ..sandbox.client import SANDBOX_CLIENT
from ..llm import LLM
from ..schema import (
    ROLE_TYPE, AgentState, Memory, Message, Segment, Role,
    ToolCall, TOOL_CHOICE_TYPE, ToolChoice, OutMessageType
)

from nonebot import logger
from nonebot import require
require("nonebot_plugin_alconna")
import nonebot_plugin_alconna as alconna


class BaseAgent(BaseModel, ABC):
    """Base agent class for handling tool/function calls with enhanced abstraction"""

    # Core attributes
    name: str = Field("toolcall", description="Unique name of the agent")
    description: Optional[str] = Field("an agent that can execute tool calls.", description="Optional agent description")

    # Prompts
    system_prompt: Optional[str] = Field(
        None, description="System-level instruction prompt"
    )
    rag_prompt: Optional[str] = Field(
        None, description="System-level rag prompt"
    )
    next_step_prompt: Optional[str] = Field(
        None, description="Prompt for determining next action"
    )

    # Dependencies
    llm: LLM = Field(default_factory=LLM, description="Language model instance")
    memory: Memory = Field(default_factory=Memory, description="Agent's memory store")
    state: AgentState = Field(
        default=AgentState.IDLE, description="Current agent state"
    )

    available_tools: ToolCollection = Field(..., description="Tools that llm can use.")
    tool_choices: TOOL_CHOICE_TYPE = ToolChoice.AUTO  # type: ignore
    special_tool_names: List[str] = Field(default_factory=list)

    tool_calls: List[ToolCall] = Field(default_factory=list)

    # Execution control
    max_steps: int = Field(default=99999999, description="Maximum steps before termination")
    current_step: int = Field(default=0, description="Current step in execution")
    max_observe: Optional[Union[int, bool]] = None

    # Whether to enable streaming output
    stream: bool = Field(default=True, description="Whether to enable streaming output")

    # Asyn queue for output
    output_queue: asyncio.Queue = Field(default=None, description="Asyn queue for output")

    # Check if the agent is stuck
    duplicate_threshold: int = 2

    # Has the agent been destroyed
    alive: bool = Field(default=True, description="Has the agent been destroyed")

    class Config:
        arbitrary_types_allowed = True
        extra = "allow"  # Allow extra fields for flexibility in subclasses

    @model_validator(mode="after")
    def initialize_agent(self) -> "BaseAgent":
        """Initialize agent with default settings if not provided."""
        if self.llm is None or not isinstance(self.llm, LLM):
            self.llm = LLM(config_name=self.name.lower())
        if not isinstance(self.memory, Memory):
            self.memory = Memory()
        return self

    @asynccontextmanager
    async def state_context(self, new_state: AgentState):
        """Context manager for safe agent state transitions.

        Args:
            new_state: The state to transition to during the context.

        Yields:
            None: Allows execution within the new state.

        Raises:
            ValueError: If the new_state is invalid.
        """
        if not isinstance(new_state, AgentState):
            raise ValueError(f"Invalid state: {new_state}")

        previous_state = self.state
        self.state = new_state
        try:
            yield
        except Exception as e:
            self.state = AgentState.ERROR  # Transition to ERROR on failure
            raise e
        finally:
            self.state = previous_state  # Revert to previous state

    def update_memory(
        self,
        role: ROLE_TYPE,  # type: ignore
        content: Optional[str | alconna.UniMessage | List[Segment | alconna.Segment]] = None,
        **kwargs,
    ) -> None:
        """Add a message to the agent's memory.

        Args:
            role: The role of the message sender (user, system, assistant, tool).
            content: The message content.
            **kwargs: Additional arguments (e.g., tool_call_id for tool messages).

        Raises:
            ValueError: If the role is unsupported.
        """
        message_map = {
            Role.USER: Message.user_message,
            Role.SYSTEM: Message.system_message,
            Role.ASSISTANT: Message.assistant_message,
            Role.TOOL: lambda content, **kw: Message.tool_message(content, **kw),
        }

        if role not in message_map:
            raise ValueError(f"Unsupported message role: {role}")

        # Create message with appropriate parameters based on role
        kwargs = kwargs if role == Role.TOOL else {}
        self.memory.add_message(message_map[role](content, **kwargs))

    def handle_stuck_state(self):
        """Handle stuck state by adding a prompt to change strategy"""
        stuck_prompt = "\
        Observed duplicate responses. Consider new strategies and avoid repeating ineffective paths already attempted."
        self.next_step_prompt = f"{stuck_prompt}\n{self.next_step_prompt}"
        logger.warning(f"Agent detected stuck state. Added prompt: {stuck_prompt}")

    def is_stuck(self) -> bool:
        """Check if the agent is stuck in a loop by detecting duplicate content"""
        # if len(self.memory.messages) < 2:
        if len(self.memory) < 2:
            return False

        last_message = self.memory.messages[-1]
        if not last_message.content:
            return False

        # Count identical content occurrences
        duplicate_count = sum(
            1
            for msg in reversed(self.memory.messages[:-1])
            if msg.role == Role.ASSISTANT and msg.content_equals(last_message)
        )

        return duplicate_count >= self.duplicate_threshold

    async def _handle_special_tool(self, name: str, result: Any, **kwargs):
        """Handle special tool execution and state changes"""
        if not self._is_special_tool(name):
            return

        if self._should_finish_execution(name=name, result=result, **kwargs):
            # Set agent state to finished
            logger.info(f"🏁 Special tool '{name}' has completed the task!")
            self.state = AgentState.FINISHED

    @staticmethod
    def _should_finish_execution(**kwargs) -> bool:
        """Determine if tool execution should finish the agent"""
        return True

    def _is_special_tool(self, name: str) -> bool:
        """Check if tool name is in special tools list"""
        return name.lower() in [n.lower() for n in self.special_tool_names]

    async def cleanup(self):
        """Clean up resources used by the agent's tools."""
        logger.info(f"🧹 Cleaning up resources for agent '{self.name}'...")
        if self.available_tools:
            for tool_name, tool_instance in self.available_tools.tool_map.items():
                if hasattr(tool_instance, "cleanup") and asyncio.iscoroutinefunction(
                    tool_instance.cleanup
                ):
                    try:
                        logger.debug(f"🧼 Cleaning up tool: {tool_name}")
                        await tool_instance.cleanup()
                    except Exception as e:
                        logger.error(
                            f"🚨 Error cleaning up tool '{tool_name}': {e}", exc_info=True
                        )
        logger.info(f"✨ Cleanup complete for agent '{self.name}'.")

    async def destroy(self):
        if self.alive:
            self.alive = False
            while not self.output_queue.empty():
                self.output_queue.get_nowait()

    async def run(self, text_request: Optional[str] = None, request: Optional[Message] = None, rag_content: Optional[str] = None) -> str:
        """Execute the agent's main loop asynchronously.

        Args:
            text_request: Optional initial user's text request to process.
            request: Optional initial user's request to process.

        Returns:
            A string summarizing the execution results.

        Raises:
            RuntimeError: If the agent is not in IDLE state at start.
        """
        try:
            if self.state != AgentState.IDLE:
                raise RuntimeError(f"Cannot run agent from state: {self.state}")

            if text_request:
                self.update_memory("user", text_request)
            elif request:
                self.update_memory("user", request.content)

            self.rag_prompt = rag_content or None

            results: List[str] = []
            async with self.state_context(AgentState.RUNNING):
                while (
                    self.current_step < self.max_steps and self.state != AgentState.FINISHED
                ):
                    self.current_step += 1
                    logger.info(f"Executing step {self.current_step}/{self.max_steps}")
                    step_result = await self.step()

                    # Check for stuck state
                    if self.is_stuck():
                        self.handle_stuck_state()

                    results.append(f"Step {self.current_step}: {step_result}")

                if self.current_step >= self.max_steps:
                    self.current_step = 0
                    self.state = AgentState.IDLE
                    results.append(f"Terminated: Reached max steps ({self.max_steps})")

            self.rag_prompt = None
            await SANDBOX_CLIENT.cleanup()
            await self.output_queue.put((OutMessageType.ROUND_END, None))
            return "\n".join(results) if results else "No steps executed"

        finally:
            await self.cleanup()

    async def step(self) -> str:
        """Execute a single step: think and act."""
        should_act = await self.think()
        if not should_act:
            return "Thinking complete - no action needed"
        return await self.act()

    async def thinking_flow(self):
        system_prompt = self.system_prompt + (self.rag_prompt or '')
        response: Message = await self.llm.ask(
            messages=self.messages,
            system_msgs=(
                [Message.system_message(system_prompt)]
                if system_prompt
                else None
            ),
            tools=self.available_tools.to_params() if self.available_tools else None,
            tool_choice=self.tool_choices,
            stream=self.stream,
            output_queue=self.output_queue
        )
        return response

    async def think(self) -> bool:
        """Process current state and decide next actions using tools"""
        if self.next_step_prompt:
            self.memory.add_message(Message.user_message(self.next_step_prompt))

        try:
            # Get response with tool options
            response: Message = await self.thinking_flow()
        except ValueError:
            raise
        except Exception as e:
            # Check if this is a RetryError containing TokenLimitExceeded
            if hasattr(e, "__cause__") and isinstance(e.__cause__, TokenLimitExceeded):
                token_limit_error = e.__cause__
                logger.error(
                    f"🚨 Token limit error (from RetryError): {token_limit_error}"
                )
                self.memory.add_message(
                    Message.assistant_message(
                        f"Maximum token limit reached, cannot continue execution: {str(token_limit_error)}"
                    )
                )
                self.state = AgentState.FINISHED
                return False
            raise

        self.tool_calls = tool_calls = response.tool_calls if response else None
        content = response.content if response else None

        # Log response info
        logger.info(f"✨ {self.name}'s thoughts: {content}")
        logger.info(
            f"🛠️ {self.name} selected {len(tool_calls) if tool_calls else 0} tools to use"
        )
        if tool_calls:
            logger.info(
                f"🧰 Tools being prepared: {[call.function.name for call in tool_calls]}"
            )
            logger.info(f"🔧 Tool arguments: {tool_calls[0].function.arguments}")

        try:
            if response is None:
                raise RuntimeError("No response received from the LLM")

            # Handle different tool_choices modes
            if self.tool_choices == ToolChoice.NONE:
                if tool_calls:
                    logger.warning(
                        f"🤔 Hmm, {self.name} tried to use tools when they weren't available!"
                    )
                if content:
                    self.memory.add_message(Message.assistant_message(content))
                    return True
                return False

            # Create and add assistant message
            self.memory.add_message(response)

            if self.tool_choices == ToolChoice.REQUIRED and not self.tool_calls:
                return True  # Will be handled in act()

            # For 'auto' mode, continue with content if no commands but content exists
            if self.tool_choices == ToolChoice.AUTO and not self.tool_calls:
                return bool(content)

            return bool(self.tool_calls)
        except Exception as e:
            logger.error(f"🚨 Oops! The {self.name}'s thinking process hit a snag: {e}")
            self.memory.add_message(
                Message.assistant_message(
                    f"Error encountered while processing: {str(e)}"
                )
            )
            return False

    async def act(self) -> str:
        """Execute tool calls and handle their results"""
        if not self.tool_calls:
            if self.tool_choices == ToolChoice.REQUIRED:
                raise ValueError("Tool calls required but none provided")

            # Return last message content if no tool calls
            return self.messages[-1].extract_plain_text() or "No content or commands to execute"

        results = []
        for command in self.tool_calls:
            tool_name = command.function.name
            result = await self.execute_tool(command)

            observation = (
                f"Observed output of cmd `{tool_name}` executed:\n{str(result)}"
                if result
                else f"Cmd `{tool_name}` completed with no output"
            )
            await self.output_queue.put((OutMessageType.TOOL_CONTENT, observation))

            if self.max_observe:
                observation = observation[: self.max_observe]

            logger.info(
                f"🎯 Tool '{tool_name}' completed its mission! Result: {observation}"
            )

            # Add tool response to memory
            tool_msg = Message.tool_message(
                content=observation,
                tool_call_id=command.id,
                name=tool_name
            )
            self.memory.add_message(tool_msg)
            results.append(observation)

        return "\n\n".join(results)

    async def execute_tool(self, command: ToolCall) -> ToolResult:
        """Execute a single tool call with robust error handling"""
        if not command or not command.function or not command.function.name:
            return ToolResult(error="Invalid command format")

        if not self.available_tools:
            return ToolResult(error="There are no available tools")

        name = command.function.name
        if name not in self.available_tools.tool_map:
            return ToolResult(error=f"Unknown tool '{name}'")

        try:
            # Parse arguments
            args = json.loads(command.function.arguments or "{}")

            # Execute the tool
            logger.info(f"🔧 Activating tool: '{name}'...")
            result = await self.available_tools.execute(name=name, tool_input=args)

            # Handle special tools
            await self._handle_special_tool(name=name, result=result)

            return result
        except json.JSONDecodeError:
            error_msg = f"Error parsing arguments for {name}: Invalid JSON format"
            logger.error(
                f"📝 Oops! The arguments for '{name}' don't make sense - invalid JSON, arguments:{command.function.arguments}"
            )
            return ToolResult(error=error_msg)
        except Exception as e:
            error_msg = f"⚠️ Tool '{name}' encountered a problem: {str(e)}"
            logger.exception(error_msg)
            return ToolResult(error=error_msg)

    @property
    def messages(self) -> List[Message]:
        """Retrieve a list of messages from the agent's memory."""
        return self.memory.messages

    @messages.setter
    def messages(self, value: List[Message]):
        """Set the list of messages in the agent's memory."""
        self.memory.set_messages(value)
        # self.memory.messages = value

    @property
    def au_message_count(self) -> int:
        return self.memory.au_message_count

    @property
    def au_message_mark(self) -> int:
        return self.memory.au_message_mark
