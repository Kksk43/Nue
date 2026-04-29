import math
from typing import Dict, List, Optional, Union
import asyncio

import tiktoken
from openai import (
    APIError,
    AsyncAzureOpenAI,
    AsyncOpenAI,
    AuthenticationError,
    OpenAIError,
    RateLimitError,
)
from openai.types.chat import ChatCompletion, ChatCompletionMessage
from tenacity import (
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_random_exponential,
)

from .config import LLMSettings, config
from .exceptions import TokenLimitExceeded
from . import schema
from .schema import (
    ROLE_VALUES,
    TOOL_CHOICE_TYPE,
    TOOL_CHOICE_VALUES,
    Message,
    ToolChoice,
    OutMessageType,
)

from nonebot import logger


REASONING_MODELS = []
VL_MODELS = [
    "qwen3-vl-plus"
]
ALLMODAL_MODELS = [
    "qwen-omni-turbo",
    "qwen3-omni-flash"
]
FUNCTION_CALL_MODELS = [
    "qwen3-max",
    "qwen-plus",
    "qwen3-vl-plus"
]


class TokenCounter:
    # Token constants
    BASE_MESSAGE_TOKENS = 4
    FORMAT_TOKENS = 2
    LOW_DETAIL_IMAGE_TOKENS = 85
    HIGH_DETAIL_TILE_TOKENS = 170

    # Image processing constants
    MAX_SIZE = 2048
    HIGH_DETAIL_TARGET_SHORT_SIDE = 768
    TILE_SIZE = 512

    def __init__(self, tokenizer):
        self.tokenizer = tokenizer

    def count_text(self, text: str) -> int:
        """Calculate tokens for a text string"""
        return 0 if not text else len(self.tokenizer.encode(text))

    def count_image(self, image_item: dict) -> int:
        """
        Calculate tokens for an image based on detail level and dimensions

        For "low" detail: fixed 85 tokens
        For "high" detail:
        1. Scale to fit in 2048x2048 square
        2. Scale shortest side to 768px
        3. Count 512px tiles (170 tokens each)
        4. Add 85 tokens
        """
        detail = image_item.get("detail", "medium")

        # For low detail, always return fixed token count
        if detail == "low":
            return self.LOW_DETAIL_IMAGE_TOKENS

        # For medium detail (default in OpenAI), use high detail calculation
        # OpenAI doesn't specify a separate calculation for medium

        # For high detail, calculate based on dimensions if available
        if detail == "high" or detail == "medium":
            # If dimensions are provided in the image_item
            if "dimensions" in image_item:
                width, height = image_item["dimensions"]
                return self._calculate_high_detail_tokens(width, height)

        return (
            self._calculate_high_detail_tokens(1024, 1024) if detail == "high" else 1024
        )

    def _calculate_high_detail_tokens(self, width: int, height: int) -> int:
        """Calculate tokens for high detail images based on dimensions"""
        # Step 1: Scale to fit in MAX_SIZE x MAX_SIZE square
        if width > self.MAX_SIZE or height > self.MAX_SIZE:
            scale = self.MAX_SIZE / max(width, height)
            width = int(width * scale)
            height = int(height * scale)

        # Step 2: Scale so shortest side is HIGH_DETAIL_TARGET_SHORT_SIDE
        scale = self.HIGH_DETAIL_TARGET_SHORT_SIDE / min(width, height)
        scaled_width = int(width * scale)
        scaled_height = int(height * scale)

        # Step 3: Count number of 512px tiles
        tiles_x = math.ceil(scaled_width / self.TILE_SIZE)
        tiles_y = math.ceil(scaled_height / self.TILE_SIZE)
        total_tiles = tiles_x * tiles_y

        # Step 4: Calculate final token count
        return (
            total_tiles * self.HIGH_DETAIL_TILE_TOKENS
        ) + self.LOW_DETAIL_IMAGE_TOKENS

    def count_content(self, content: Union[str, List[Union[str, dict]]]) -> int:
        """Calculate tokens for message content"""
        if not content:
            return 0

        if isinstance(content, str):
            return self.count_text(content)

        token_count = 0
        for item in content:
            if isinstance(item, str):
                token_count += self.count_text(item)
            elif isinstance(item, dict):
                if "text" in item:
                    token_count += self.count_text(item["text"])
                elif "image_url" in item:
                    token_count += self.count_image(item)
        return token_count

    def count_tool_calls(self, tool_calls: List[dict]) -> int:
        """Calculate tokens for tool calls"""
        token_count = 0
        for tool_call in tool_calls:
            if "function" in tool_call:
                function = tool_call["function"]
                token_count += self.count_text(function.get("name", ""))
                token_count += self.count_text(function.get("arguments", ""))
        return token_count

    def count_message_tokens(self, messages: List[dict]) -> int:
        """Calculate the total number of tokens in a message list"""
        total_tokens = self.FORMAT_TOKENS  # Base format tokens

        for message in messages:
            tokens = self.BASE_MESSAGE_TOKENS  # Base tokens per message

            # Add role tokens
            tokens += self.count_text(message.get("role", ""))

            # Add content tokens
            if "content" in message:
                tokens += self.count_content(message["content"])

            # Add tool calls tokens
            if "tool_calls" in message:
                tokens += self.count_tool_calls(message["tool_calls"])

            # Add name and tool_call_id tokens
            tokens += self.count_text(message.get("name", ""))
            tokens += self.count_text(message.get("tool_call_id", ""))

            total_tokens += tokens

        return total_tokens


class LLM:
    _instances: Dict[str, "LLM"] = {}

    def __new__(
        cls, config_name: str = "default", llm_config: Optional[LLMSettings | Dict] = None
    ):
        if config_name not in cls._instances:
            instance = super().__new__(cls)
            instance.__init__(config_name, llm_config)
            cls._instances[config_name] = instance
        return cls._instances[config_name]

    def __init__(
        self, config_name: str = "default", llm_config: Optional[LLMSettings | Dict] = None
    ):
        if not hasattr(self, "client"):  # Only initialize if not already initialized
            if llm_config:
                if isinstance(llm_config, dict):
                    llm_config = LLMSettings(**llm_config)
            else:
                llm_config = config.llm["default"]
            self.model = llm_config.model
            self.max_tokens = llm_config.max_tokens
            self.temperature = llm_config.temperature
            self.api_type = llm_config.api_type
            self.api_key = llm_config.api_key
            self.api_version = llm_config.api_version
            self.base_url = llm_config.base_url

            # Add token counting related attributes
            self.total_input_tokens = 0
            self.total_completion_tokens = 0
            self.max_input_tokens = (
                llm_config.max_input_tokens
                if hasattr(llm_config, "max_input_tokens")
                else None
            )

            # Initialize tokenizer
            try:
                self.tokenizer = tiktoken.encoding_for_model(self.model)
            except KeyError:
                # If the model is not in tiktoken's presets, use cl100k_base as default
                self.tokenizer = tiktoken.get_encoding("cl100k_base")

            self.client = AsyncOpenAI(api_key=self.api_key, base_url=self.base_url)
            self.token_counter = TokenCounter(self.tokenizer)

    def count_tokens(self, text: str) -> int:
        """Calculate the number of tokens in a text"""
        if not text:
            return 0
        return len(self.tokenizer.encode(text))

    def count_message_tokens(self, messages: List[dict]) -> int:
        return self.token_counter.count_message_tokens(messages)

    def update_token_count(self, input_tokens: int, completion_tokens: int = 0) -> None:
        """Update token counts"""
        # Only track tokens if max_input_tokens is set
        self.total_input_tokens += input_tokens
        self.total_completion_tokens += completion_tokens
        logger.info(
            f"Token usage: Input={input_tokens}, Completion={completion_tokens}, "
            f"Cumulative Input={self.total_input_tokens}, Cumulative Completion={self.total_completion_tokens}, "
            f"Total={input_tokens + completion_tokens}, Cumulative Total={self.total_input_tokens + self.total_completion_tokens}"
        )

    def check_token_limit(self, input_tokens: int) -> bool:
        """Check if token limits are exceeded"""
        if self.max_input_tokens is not None:
            return (self.total_input_tokens + input_tokens) <= self.max_input_tokens
        # If max_input_tokens is not set, always return True
        return True

    def get_limit_error_message(self, input_tokens: int) -> str:
        """Generate error message for token limit exceeded"""
        if (
            self.max_input_tokens is not None
            and (self.total_input_tokens + input_tokens) > self.max_input_tokens
        ):
            return f"Request may exceed input token limit (Current: {self.total_input_tokens}, Needed: {input_tokens}, Max: {self.max_input_tokens})"

        return "Token limit exceeded"

    @staticmethod
    def format_messages(
        messages: List[Union[dict, Message]],
        supports_images: bool = False,
        supports_audios: bool = False,
        supports_videos: bool = False,
    ) -> List[dict]:
        """
        Format messages for LLM by converting them to OpenAI message format.

        Args:
            messages: List of messages that can be either dict or Message objects
            supports_images: Flag indicating if the target model supports image inputs
            supports_audios: Flag indicating if the target model supports audio inputs
            supports_videos: Flag indicating if the target model supports video inputs

        Returns:
            List[dict]: List of formatted messages in OpenAI format

        Examples:
            >>> msgs = [
            ...     Message.system_message("You are a helpful assistant"),
            ...     {"role": "user", "content": "Hello"},
            ...     Message.user_message("How are you?")
            ... ]
            >>> formatted = LLM.format_messages(msgs)
        """
        formatted_messages = []

        exclude_types = tuple(
            ([] if supports_images else [schema.Image]) +
            ([] if supports_audios else [schema.Audio]) +
            ([] if supports_videos else [schema.Video])
        )
        for message in messages:
            # Convert Message objects to dictionaries
            if isinstance(message, Message):
                formatted_messages.append(
                    message.to_openai_format(exclude_types=exclude_types)
                )

            elif isinstance(message, dict):
                formatted_messages.append(message)

            else:
                raise TypeError(f"Unsupported message type: {type(message)}")

        return formatted_messages

    @retry(
        wait=wait_random_exponential(min=1, max=60),
        stop=stop_after_attempt(6),
        retry=retry_if_exception_type(
            (OpenAIError, Exception, ValueError)
        ),  # Don't retry TokenLimitExceeded
    )
    async def ask(
        self,
        messages: List[Union[dict, Message]],
        system_msgs: Optional[List[Union[dict, Message]]] = None,
        timeout: int = 300,
        tools: Optional[List[dict]] = None,
        tool_choice: TOOL_CHOICE_TYPE = ToolChoice.AUTO,  # type: ignore
        temperature: Optional[float] = None,
        stream: Optional[bool] = True,
        output_queue: asyncio.Queue = None,
        alternative_models: List[str] = None,
        **kwargs,
    ) -> Message | None:
        """
        Ask LLM using functions/tools and return the response.

        Args:
            messages: List of conversation messages
            system_msgs: Optional system messages to prepend
            timeout: Request timeout in seconds
            tools: List of tools to use
            tool_choice: Tool choice strategy
            temperature (float): Sampling temperature for the response
            stream (bool): Whether to stream the response
            output_queue: Asyn queue for data transfer
            **kwargs: Additional completion arguments

        Raises:
            TokenLimitExceeded: If token limits are exceeded
            ValueError: If tools, tool_choice, or messages are invalid
            OpenAIError: If API call fails after retries
            Exception: For unexpected errors
        """
        try:
            # Validate tool_choice
            if tool_choice not in TOOL_CHOICE_VALUES:
                raise ValueError(f"Invalid tool_choice: {tool_choice}")

            _model_using = self.model

            while True:
                # Check if the model supports images
                supports_images = _model_using in ALLMODAL_MODELS + VL_MODELS
                supports_audios = _model_using in ALLMODAL_MODELS
                supports_videos = _model_using in ALLMODAL_MODELS + VL_MODELS

                # Format messages with image support
                if system_msgs:
                    messages = system_msgs + messages
                
                messages = self.format_messages(messages, supports_images, supports_audios, supports_videos)

                # Calculate input token count
                input_tokens = self.count_message_tokens(messages)

                # If there are tools, calculate token count for tool descriptions
                tools_tokens = 0
                if tools:
                    for tool in tools:
                        tools_tokens += self.count_tokens(str(tool))

                input_tokens += tools_tokens

                # Check if token limits are exceeded
                if not self.check_token_limit(input_tokens):
                    error_message = self.get_limit_error_message(input_tokens)
                    # Raise a special exception that won't be retried
                    raise TokenLimitExceeded(error_message)

                # Validate tools if provided
                if tools:
                    for tool in tools:
                        if not isinstance(tool, dict) or "type" not in tool:
                            raise ValueError("Each tool must be a dict with 'type' field")

                # Set up the completion request
                params = {
                    "model": _model_using,
                    "messages": messages,
                    "timeout": timeout,
                    "stream": stream,
                    **kwargs,
                }

                if tools:
                    params["tools"] = tools
                    params["tool_choice"] = tool_choice

                if _model_using in REASONING_MODELS:
                    params["max_completion_tokens"] = self.max_tokens
                else:
                    params["max_tokens"] = self.max_tokens
                    params["temperature"] = (
                        temperature if temperature is not None else self.temperature
                    )

                response: ChatCompletion = await self.client.chat.completions.create(
                    **params
                )

                message = None
                if stream:
                    if output_queue:
                        await output_queue.put((OutMessageType.ASSISTANT_CONTENT_STREAM_START, None))
                    full_content = ""
                    tool_calls_dict = {}
                    async for chunk in response:
                        delta = chunk.choices[0].delta

                        if delta.content is not None and delta.content:
                            if output_queue:
                                await output_queue.put((OutMessageType.ASSISTANT_CONTENT_STREAM, delta.content))
                            full_content += delta.content

                        if delta.tool_calls:
                            for tool_delta in delta.tool_calls:
                                index = tool_delta.index
                                if index not in tool_calls_dict:
                                    tool_calls_dict[index] = {
                                        "id": tool_delta.id,
                                        "type": tool_delta.type,
                                        "function": {
                                            "name": tool_delta.function.name,
                                            "arguments": ""
                                        }
                                    }
                                if tool_delta.function and tool_delta.function.arguments:
                                    tool_calls_dict[index]["function"]["arguments"] += tool_delta.function.arguments

                    if output_queue:
                        await output_queue.put((OutMessageType.ASSISTANT_CONTENT_STREAM_END, None))

                    # Check if response is valid
                    if not full_content and not tool_calls_dict:
                        if alternative_models:
                            logger.warning(f"Invalid or empty response from LLM {_model_using}, switching model {alternative_models[0]}")
                            _model_using = alternative_models.pop(0)
                            continue
                        else:
                            raise ValueError(f"Invalid or empty response from LLM {_model_using}, no alternative models.")

                    # Build message dict
                    message = {"role": "assistant"}
                    message["content"] = full_content if full_content else None
                    if tool_calls_dict:
                        message["tool_calls"] = [
                            tool_calls_dict[i] | {'index': i} for i in sorted(tool_calls_dict.keys())
                        ]

                    # Update token counts
                    self.update_token_count(
                        input_tokens, self.count_message_tokens([message])
                    )

                    # Convert to Message obj
                    message["content"] = [schema.Text(text=message["content"])] if message["content"] else None
                    message = Message(**message)  # type: ignore

                else:
                    # Check if response is valid
                    if not response.choices or not response.choices[0].message:
                        logger.error(response)
                        # raise ValueError("Invalid or empty response from LLM")
                        return None

                    # Get Message obj
                    message = response.choices[0].message

                    # Transfer content
                    if output_queue:
                        await output_queue.put((OutMessageType.ASSISTANT_CONTENT, message.content))

                    # Update token counts
                    self.update_token_count(
                        response.usage.prompt_tokens, response.usage.completion_tokens
                    )

                    if not message.content and not message.tool_calls:
                        if alternative_models:
                            logger.warning(f"Invalid or empty response from LLM {_model_using}, switching model {alternative_models[0]}")
                            _model_using = alternative_models.pop(0)
                            continue
                        else:
                            raise ValueError(f"Invalid or empty response from LLM {_model_using}, no alternative models.")

                    message = Message.assistant_message(
                        message.content, tool_calls=message.tool_calls
                    )
                break

            return message

        except TokenLimitExceeded:
            raise
        except ValueError as ve:
            logger.error(f"Validation error in ask: {ve}")
            raise
        except OpenAIError as oe:
            logger.error(f"OpenAI API error: {oe}")
            if isinstance(oe, AuthenticationError):
                logger.error("Authentication failed. Check API key.")
            elif isinstance(oe, RateLimitError):
                logger.error("Rate limit exceeded. Consider increasing retry attempts.")
            elif isinstance(oe, APIError):
                logger.error(f"API error: {oe}")
            raise
        except Exception as e:
            logger.error(f"Unexpected error in ask: {e}")
            raise
