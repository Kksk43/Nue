from nonebot import require
require("nonebot_plugin_alconna")
import nonebot_plugin_alconna as alconna
from nonebot import logger

from enum import Enum
from typing import Any, List, Dict, Literal, Optional, Union

# from fastapi import requests
from pydantic import BaseModel, Field, ValidationError

from openai.types.chat.chat_completion_message_tool_call import Function as CCFunction
import os
import base64
import requests
import mimetypes
import copy
import json
import re


class Role(str, Enum):
    """Message role options"""

    SYSTEM = "system"
    USER = "user"
    ASSISTANT = "assistant"
    TOOL = "tool"


ROLE_VALUES = tuple(role.value for role in Role)
ROLE_TYPE = Literal[ROLE_VALUES]  # type: ignore


class ToolChoice(str, Enum):
    """Tool choice options"""

    NONE = "none"
    AUTO = "auto"
    REQUIRED = "required"


TOOL_CHOICE_VALUES = tuple(choice.value for choice in ToolChoice)
TOOL_CHOICE_TYPE = Literal[TOOL_CHOICE_VALUES]  # type: ignore


class AgentState(str, Enum):
    """Agent execution states"""

    IDLE = "IDLE"
    RUNNING = "RUNNING"
    FINISHED = "FINISHED"
    ERROR = "ERROR"


class OutMessageType(Enum):
    ASSISTANT_CONTENT = 1
    ASSISTANT_CONTENT_STREAM_START = 2
    ASSISTANT_CONTENT_STREAM = 3
    ASSISTANT_CONTENT_STREAM_END = 4
    TOOL_CONTENT = 5
    ROUND_END = 6


class Function(BaseModel):
    name: str
    arguments: str


class ToolCall(BaseModel):
    """Represents a tool/function call in a message"""

    id: str
    type: str = "function"
    function: Function

    def to_openai_format(self) -> dict:
        tool_call = {"function": self.function.model_dump()}
        if self.id and self.id != "":
            tool_call["id"] = self.id
        if self.function:
            tool_call["type"] = self.type
        return tool_call


def is_valid_multimodal_url(url):
    try:
        response = requests.get(url, stream=True)
        response.raise_for_status()

        if response.status_code == 200:
            content_type = response.headers.get('Content-Type', '')
            logger.info(f"Success with content-Type: {content_type}")
            return True
        else:
            logger.info(f"Error: URL {url} returned status code {response.status_code}")
            return False

    except requests.RequestException as e:
        logger.info(print(f"Request failed for URL {url}: {e}"))
        return False


class Segment(BaseModel):
    """Message Segment Base Class"""

    model_config = {"extra": "ignore"}

    type: str = Field(...)
    """Message segment type"""

    def __eq__(self, other):
        if not isinstance(other, Segment):
            return False
        return self.type == other.type

    @classmethod
    def from_alconna(
        cls,
        uni_seg: alconna.Segment
    ) -> "Segment":
        if isinstance(uni_seg, alconna.Text):
            return Text(text=uni_seg.text)

        elif isinstance(uni_seg, alconna.uniseg.segment.Media):
            media_cls = ALCONNA_NAI_SEGMENT_MAP[type(uni_seg)]
            if not uni_seg.path and not uni_seg.url:
                raise ValueError(f"{type(uni_seg)} segment must have either url or path")

            seg = None
            if uni_seg.url:
                seg = media_cls.from_url(url=uni_seg.url, name=uni_seg.name, path=uni_seg.path, mimetype=uni_seg.mimetype)

            if not seg and uni_seg.raw and isinstance(uni_seg.raw, bytes):
                seg = media_cls.from_bytes(raw_bytes=uni_seg.raw, name=uni_seg.name, path=uni_seg.path, url=uni_seg.url, mimetype=uni_seg.mimetype)

            if not seg and uni_seg.path:
                seg = media_cls.from_path(path=uni_seg.path, name=uni_seg.name, url=uni_seg.url, mimetype=uni_seg.mimetype)

            if not seg:
                raise ValueError(f"Failed to create media segment.")
            return seg

        else:
            raise TypeError(f"Unsupported segment type: {type(uni_seg)}")

    @classmethod
    def from_dict(
        cls,
        seg_dict: Dict
    ) -> "Segment":
        if "type" not in seg_dict:
            raise ValueError("Missing 'type' field in segment dict")
        if seg_dict["type"] not in NAI_SEGMENT_MAP:
            raise ValueError(f"Unsupported segment type: {seg_dict['type']}")

        seg_cls = NAI_SEGMENT_MAP[seg_dict["type"]]
        if issubclass(seg_cls, Text):
            return Text(text=seg_dict["text"])

        elif issubclass(seg_cls, Media):
            if ('path' not in seg_dict or not seg_dict['path']) and ('url' not in seg_dict or not seg_dict['url']):
                raise ValueError(f"{seg_cls} segment must have either url or path")

            seg = None
            if 'url' in seg_dict and seg_dict['url']:
                seg = seg_cls.from_url(**seg_dict)

            if not seg and 'raw' in seg_dict and seg_dict['raw'] and isinstance(seg_dict['raw'], bytes):
                seg = seg_cls.from_bytes(**seg_dict)

            if not seg and 'path' in seg_dict and seg_dict['path']:
                seg = seg_cls.from_path(**seg_dict)

            if not seg:
                raise ValueError(f"Failed to create media segment.")
            return seg

        else:
            raise TypeError(f"Unsupported segment type: {seg_cls}")

class Text(Segment):
    """The Text object represents a simple text segment."""

    type: str = Field(default="text")
    text: str

    def __eq__(self, other):
        if not super().__eq__(other):
            return False
        if not isinstance(other, Text):
            return False
        return self.text == other.text

class Media(Segment):
    """Represents a media file"""

    id: Optional[str] = Field(default=None)
    url: Optional[str] = Field(default=None)
    name: Optional[str] = Field(default=None)
    path: Optional[str] = Field(default=None)
    mimetype: Optional[str] = Field(default=None)
    media_base64: Optional[str] = Field(default=None)

    def __eq__(self, other):
        if not super().__eq__(other):
            return False
        if not isinstance(other, Media):
            return False
        return (
            self.id == other.id and
            self.url == other.url and
            self.name == other.name and
            self.path == other.path and
            self.mimetype == other.mimetype and
            self.media_base64 == other.media_base64
        )

    @classmethod
    def from_path(
        cls,
        path: str,
        id: str = None,
        name: str = None,
        url: str = None,
        mimetype: Optional[str] = None,
        **kwargs
    ) -> "Media":
        if not os.path.exists(path):
            return None

        with open(path, "rb") as f:
            media_base64 = base64.b64encode(f.read()).decode('utf-8')

        mimetype = mimetype or mimetypes.guess_type(path)[0]
        return cls(
            id=id,
            url=url,
            name=name or os.path.basename(path),
            path=path,
            mimetype=mimetype,
            media_base64=media_base64
        )

    @classmethod
    def from_url(
        cls,
        url: str,
        id: str = None,
        name: str = None,
        path: str = None,
        mimetype: Optional[str] = None,
        download: bool = False,
        **kwargs
    ) -> "Media":
        if not is_valid_multimodal_url(url):
            return None

        media_base64 = None
        # if download:
        #     response = requests.get(url)
        #     media_base64 = base64.b64encode(response.content).decode('utf-8')
        #     mimetype = mimetype or response.headers.get("Content-Type")

        return cls(
            id=id,
            url=url,
            name=os.path.basename(path) if path else (name or os.path.basename(url)),
            path=path,
            mimetype=mimetype,
            media_base64=media_base64
        )

    @classmethod
    def from_bytes(
        cls,
        raw_bytes: bytes,
        id: str = None,
        name: str = None,
        path: str = None,
        url: str = None,
        mimetype: Optional[str] = None,
        **kwargs
    ) -> "Media":
        media_base64 = base64.b64encode(raw_bytes).decode('utf-8')
        mimetype = mimetype or mimetypes.guess_type(path)[0]
        return cls(
            id=id,
            url=url,
            name=name or (os.path.basename(path) if path else None),
            path=path,
            mimetype=mimetype,
            media_base64=media_base64
        )

    def model_dump(self, discard_base64=True, *args, **kwargs):
        data = super().model_dump(*args, **kwargs)
        if discard_base64:
            data.pop("media_base64", None)
        return data

class Image(Media):
    """The Image object represents a single image segment."""

    type: str = Field(default="image")

    def __eq__(self, other):
        if not super().__eq__(other):
            return False
        if not isinstance(other, Image):
            return False
        return True

class Audio(Media):
    """The "Audio" object represents a single audio clip."""

    type: str = Field(default="audio")

    def __eq__(self, other):
        if not super().__eq__(other):
            return False
        if not isinstance(other, Audio):
            return False
        return True

class Video(Media):
    """The "Video" object represents a single video clip."""

    type: str = Field(default="video")

    def __eq__(self, other):
        if not super().__eq__(other):
            return False
        if not isinstance(other, Video):
            return False
        return True

ALCONNA_NAI_SEGMENT_MAP = {
    alconna.Text: Text,
    alconna.Image: Image,
    alconna.Voice: Audio,
    alconna.Audio: Audio,
    alconna.Video: Video,
}

NAI_SEGMENT_MAP = {
    "text": Text,
    "image": Image,
    "audio": Audio,
    "video": Video
}


class Message(BaseModel):
    """Represents a chat message in the conversation"""

    model_config = {"extra": "ignore"}

    role: ROLE_TYPE = Field(...)  # type: ignore
    content: Optional[List[Segment]] = Field(default=None)
    tool_calls: Optional[List[ToolCall]] = Field(default=None)
    name: Optional[str] = Field(default=None)
    tool_call_id: Optional[str] = Field(default=None)

    def __add__(self, other) -> List["Message"]:
        """Support the operations of `Message + list` or `Message + Message`"""
        if isinstance(other, list):
            return [self] + other
        elif isinstance(other, Message):
            return [self, other]
        else:
            raise TypeError(
                f"unsupported operand type(s) for +: '{type(self).__name__}' and '{type(other).__name__}'"
            )

    def __radd__(self, other) -> List["Message"]:
        """Support the operation of `list + message`"""
        if isinstance(other, list):
            return other + [self]
        else:
            raise TypeError(
                f"unsupported operand type(s) for +: '{type(other).__name__}' and '{type(self).__name__}'"
            )

    def to_openai_format(self, exclude_types: Optional[tuple[type[Segment]]] = None) -> Dict[str, Any]:
        if not self.role:
            raise ValueError("Message must have role")
        if not self.content and not self.tool_calls:
            raise ValueError("Message must have at least content or tool_calls")

        result: Dict[str, Any] = {"role": self.role}

        if self.content:
            if not any(isinstance(seg, Media) for seg in self.content):
                result["content"] = self.extract_plain_text()

            else:
                openai_content: List[Dict[str, Any]] = []
                for seg in self.content:
                    if exclude_types and isinstance(seg, exclude_types):
                        continue

                    if isinstance(seg, Text):
                        openai_content.append({"type": "text", "text": seg.text})

                    elif isinstance(seg, Image):
                        if not seg.url and not seg.media_base64:
                            raise ValueError("Image segment must have either url or media_base64")

                        data_url = None
                        if seg.media_base64:
                            mime = seg.mimetype or "image/png"
                            if not mime.startswith("image/"):
                                mime = "image/" + mime.split("/")[-1]
                            data_url = f"data:{mime};base64,{seg.media_base64}"

                        if not data_url and seg.url and is_valid_multimodal_url(seg.url):
                            data_url = seg.url

                        if not data_url and seg.path and os.path.exists(seg.path):
                            with open(seg.path, "rb") as f:
                                seg.media_base64 = base64.b64encode(f.read()).decode('utf-8')
                            data_url = f"data:{mime};base64,{seg.media_base64}"

                        if not data_url:
                            raise ValueError("Image segment could not be converted to openai format")

                        openai_content.append({
                            "type": "image_url",
                            "image_url": {"url": data_url}
                        })

                    elif isinstance(seg, Audio):
                        if not seg.url and not seg.media_base64:
                            raise ValueError("Audio segment must have either url or media_base64")

                        fmt = "mp3"
                        if seg.mimetype:
                            fmt = seg.mimetype.split("/")[-1]
                        elif seg.name:
                            ext = os.path.splitext(seg.name)[1].lstrip(".").lower()
                            if ext in ("wav", "mp3", "flac", "ogg"):
                                fmt = ext

                        data_url = None
                        if seg.media_base64:
                            data_url = f"data:;base64,{seg.media_base64}"

                        if not data_url and seg.url and is_valid_multimodal_url(seg.url):
                            data_url = seg.url

                        if not data_url and seg.path and os.path.exists(seg.path):
                            with open(seg.path, "rb") as f:
                                seg.media_base64 = base64.b64encode(f.read()).decode('utf-8')
                            data_url = f"data:{mime};base64,{seg.media_base64}"

                        if not data_url:
                            raise ValueError("Audio segment could not be converted to openai format")

                        openai_content.append({
                            "type": "input_audio",
                            "input_audio": {"data": data_url, "format": fmt}
                        })

                    elif isinstance(seg, Video):
                        if not seg.url and not seg.media_base64:                        
                            raise ValueError("Video segment must have either url or media_base64")

                        data_url = None
                        if seg.media_base64:
                            mime = seg.mimetype or "video/mp4"
                            if not mime.startswith("video/"):
                                mime = "video/" + mime.split("/")[-1]
                            data_url = f"data:{mime};base64,{seg.media_base64}"

                        if not data_url and seg.url and is_valid_multimodal_url(seg.url):
                            data_url = seg.url

                        if not data_url and seg.path and os.path.exists(seg.path):
                            with open(seg.path, "rb") as f:
                                seg.media_base64 = base64.b64encode(f.read()).decode('utf-8')
                            data_url = f"data:{mime};base64,{seg.media_base64}"

                        if not data_url:
                            raise ValueError("Video segment could not be converted to openai format")

                        openai_content.append({
                            "type": "video_url",
                            "video_url": {"url": data_url}
                        })

                    else:
                        raise TypeError(f"Unsupported segment type: {type(seg)}")

                result["content"] = openai_content

        if self.tool_calls:
            result["tool_calls"] = [tc.to_openai_format() for tc in self.tool_calls]

        # Other fields
        if self.name is not None:
            result["name"] = self.name
        if self.tool_call_id is not None:
            result["tool_call_id"] = self.tool_call_id

        return result

    def content_equals(self, other: "Message") -> bool:
        """Check if the content of two messages are equal"""
        if not self.content and not other.content:
            return True
        if not self.content or not other.content:
            return False
        if len(self.content) != len(other.content):
            return False
        for seg1, seg2 in zip(self.content, other.content):
            if seg1 != seg2:
                return False
        return True

    def extract_plain_text(self) -> str:
        """Extract the text content and concatenate it into a single string"""
        return ''.join([seg.text for seg in self.content if isinstance(seg, Text)])

    @classmethod
    def from_dict(
        cls,
        message_dict: Dict
    ) -> "Message":
        if "content" in message_dict:
            message_dict["content"] = [Segment.from_dict(seg_dict) for seg_dict in message_dict["content"]]
        return cls(**message_dict)

    @classmethod
    def user_message(
        cls,
        content: str | alconna.UniMessage | List[Segment | alconna.Segment],
    ) -> "Message":
        """Create a user message"""
        return cls(
            role=Role.USER,
            content=(
                [Text(text=content)]
                if isinstance(content, str) else
                [seg if isinstance(seg, Segment) else Segment.from_alconna(seg) for seg in content]
            )
        )

    @classmethod
    def system_message(
        cls,
        content: str | alconna.UniMessage | List[Segment | alconna.Segment],
    ) -> "Message":
        """Create a system message"""
        return cls(
            role=Role.SYSTEM,
            content=(
                [Text(text=content)]
                if isinstance(content, str) else
                [seg if isinstance(seg, Segment) else Segment.from_alconna(seg) for seg in content]
            )
        )

    @classmethod
    def assistant_message(
        cls,
        content: Optional[str | alconna.UniMessage | List[Segment | alconna.Segment]] = None,
        tool_calls: Optional[List[Any | Dict]] = None,
    ) -> "Message":
        """Create an assistant message"""
        assert content or tool_calls, "Assistant message must have at least content or tool_calls"

        if content:
            content = (
                [Text(text=content)]
                if isinstance(content, str) else
                [seg if isinstance(seg, Segment) else Segment.from_alconna(seg) for seg in content]
            )

        if tool_calls:
            tool_calls = [
                ToolCall(**call) if isinstance(call, dict) else
                ToolCall(id=call.id, function=call.function.model_dump(), type="function")
                for call in tool_calls
            ]

        return cls(
            role=Role.ASSISTANT,
            content=content or None,
            tool_calls=tool_calls or None
        )

    @classmethod
    def tool_message(
        cls,
        content: str | alconna.UniMessage | List[Segment | alconna.Segment],
        name: str,
        tool_call_id: str,
    ) -> "Message":
        """Create a tool message"""
        return cls(
            role=Role.TOOL,
            content=(
                [Text(text=content)]
                if isinstance(content, str) else
                [seg if isinstance(seg, Segment) else Segment.from_alconna(seg) for seg in content]
            ),
            name=name,
            tool_call_id=tool_call_id
        )


class Memory(BaseModel):
    messages: List[Message] = Field(default_factory=list)
    max_messages: int = Field(default=64)
    au_message_mark: int = Field(default=0)
    au_message_count: int = Field(default=0)
    history_message_count: int = Field(default=0)
    
    def _count_assistant_user_message(self, messages: List[Message]) -> int:
        counter = 0
        for message in messages:
            if message.role == Role.ASSISTANT or message.role == Role.USER:
                counter += 1
        return counter
    
    def _update_au_message_count(self) -> None:
        total_message_count = len(self)
        if total_message_count <= self.au_message_mark:
            return
        
        self.au_message_count += self._count_assistant_user_message(
            self.get_range_messages(self.au_message_mark, total_message_count))
        self.au_message_mark = total_message_count

    def _restrict_message_count(self) -> None:
        message_len = len(self.messages)
        if message_len > self.max_messages:
            delta_count = message_len - self.max_messages
            while delta_count < message_len and self.messages[delta_count].role != Role.USER:
                delta_count += 1
            self.history_message_count += delta_count
            self.messages = self.messages[delta_count:]

    def set_messages(self, messages: List[Message]) -> None:
        """Set multiple messages to memory"""
        self.au_message_mark = 0
        self.au_message_count = 0
        self.history_message_count = 0

        self.messages = messages
        self._update_au_message_count()
        self._restrict_message_count()

    def add_message(self, message: Message) -> None:
        """Add a message to memory"""
        self.messages.append(message)
        self._update_au_message_count()
        self._restrict_message_count()

    def add_messages(self, messages: List[Message]) -> None:
        """Add multiple messages to memory"""
        self.messages.extend(messages)
        self._update_au_message_count()
        self._restrict_message_count()

    def clear(self) -> None:
        """Clear all messages"""
        self.history_message_count += len(self.messages)
        self.messages.clear()

    def get_recent_messages(self, n: int) -> List[Message]:
        """Get n most recent messages"""
        if n > len(self.messages):
            return None

        return self.messages[-n:]

    def __len__(self):
        return self.history_message_count + len(self.messages)
    
    def get_range_messages(self, l: int, r: int):
        l -= self.history_message_count
        r -= self.history_message_count
        if l > r or l < 0 or r < 0 or l > len(self.messages) or r > len(self.messages):
            return None

        return self.messages[l:r]
