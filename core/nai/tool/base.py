from abc import ABC, abstractmethod
from typing import Any, Dict, Optional, Union, Type, Callable, List
from pydantic import BaseModel, Field
import json

from .. import schema

from nonebot import logger


class ToolResult(BaseModel):
    """Represents the result of a tool execution."""

    output: List[schema.Segment] = Field(default=None)
    error: Optional[str] = Field(default=None)
    system: Optional[str] = Field(default=None)

    class Config:
        arbitrary_types_allowed = True

    def __bool__(self):
        return any(getattr(self, field) for field in self.__fields__)

    def __add__(self, other: "ToolResult"):
        def combine_fields(
            field: Optional[str | List[schema.Segment]],
            other_field: Optional[str | List[schema.Segment]],
            to_segment_list: bool = False
        ):
            if to_segment_list:
                if isinstance(field, str):
                    field = [schema.Text(text=field)]
                if isinstance(other_field, str):
                    other_field = [schema.Text(text=other_field)]

            if field and other_field:
                return field + other_field
            return field or other_field

        return ToolResult(
            output=combine_fields(self.output, other.output, True),
            error=combine_fields(self.error, other.error),
            system=combine_fields(self.system, other.system),
        )

    def __str__(self):
        return f"Error: {self.error}" if self.error else self._extract_plain_text()

    def _extract_plain_text(self) -> str:
        """Extract the text content and concatenate it into a single string"""
        return ''.join([seg.text for seg in self.output if isinstance(seg, schema.Text)])

    @classmethod
    def create(
        cls,
        output: str | List[schema.Segment] = None,
        error: str = None,
        system: str = None
    ) -> "ToolResult":
        """Create instances given different allowed parameters"""
        if output and isinstance(output, str):
            output = [schema.Text(text=output)]
        return cls(
            output=output or None,
            error=error,
            system=system
        )

    def replace(self, **kwargs):
        """Returns a new ToolResult with the given fields replaced."""
        # return self.copy(update=kwargs)
        return type(self)(**{**self.dict(), **kwargs})


class BaseTool(ABC, BaseModel):
    """Consolidated base class for all tools combining BaseModel and Tool functionality.

    Provides:
    - Pydantic model validation
    - Schema registration
    - Standardized result handling
    - Abstract execution interface

    Attributes:
        name (str): Tool name
        description (str): Tool description
        parameters (BaseModel): Tool parameters schema
        _schemas (Dict[str, List[ToolSchema]]): Registered method schemas
    """

    name: str
    description: str
    parameters: Type[BaseModel]

    class Config:
        arbitrary_types_allowed = True
        underscore_attrs_are_private = False

    async def __call__(self, **kwargs) -> Any:
        """Execute the tool with given parameters."""
        return await self.execute(**kwargs)

    @abstractmethod
    async def execute(self, **kwargs) -> Any:
        """Execute the tool with given parameters."""

    def to_param(self) -> Dict:
        """Convert tool to function call format.

        Returns:
            Dictionary with tool metadata in OpenAI function calling format
        """
        parameters = self.parameters.model_json_schema()
        parameters.pop('title', None)
        for _property in parameters['properties'].values():
            _property.pop('title', None)
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": parameters,
            },
        }

    def success_response(self, data: Union[Dict[str, Any], str]) -> ToolResult:
        """Create a successful tool result.

        Args:
            data: Result data (dictionary or string)

        Returns:
            ToolResult with success=True and formatted output
        """
        if isinstance(data, str):
            text = data
        else:
            text = json.dumps(data, indent=2)
        logger.debug(f"Created success response for {self.__class__.__name__}")
        return ToolResult.create(output=text)

    def fail_response(self, msg: str) -> ToolResult:
        """Create a failed tool result.

        Args:
            msg: Error message describing the failure

        Returns:
            ToolResult with success=False and error message
        """
        logger.debug(f"Tool {self.__class__.__name__} returned failed result: {msg}")
        return ToolResult.create(error=msg)
