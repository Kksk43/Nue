from pydantic import BaseModel, Field
from typing import List, Dict, Any

from nonebot import logger

from ..nai.llm import LLM
from ..nai.config import config
from ..nai.schema import Message, Text, Audio
import copy


_LLM_CONFIG = copy.deepcopy(config.llm["vla"])


class STT(BaseModel):
    llm: LLM = Field(default_factory=lambda: LLM("stt_llm_config", llm_config=_LLM_CONFIG), description="Audio-Language model instance")

    class Config:
        arbitrary_types_allowed = True

    async def __call__(self, **kwargs) -> Any:
        """Execute the tool with given parameters."""
        return await self.execute(**kwargs)

    async def execute(
        self,
        audio_paths: List[str],
    ) -> Dict[str, str]:
        result = {}
        for i, path in enumerate(audio_paths):
            response = None
            try:
                response: Message = await self.llm.ask(
                    messages=[Message.user_message([
                        Audio.from_path(path),
                        Text(text="Transcribe the Chinese speech in the audio. If no clear spoken content is detected, respond with `No text recognized`")
                    ])],
                    stream=False,
                    modalities=["text"]
                )
            except Exception as e:
                logger.error(f"There is a problem with the analysis of audio {path}: {str(e)}")
                response = None

            response_text = response.extract_plain_text() if response else ""
            if response_text == "No text recognized":
                response_text = ""

            result[f"Audio ({i+1})"] = response_text

        return result
