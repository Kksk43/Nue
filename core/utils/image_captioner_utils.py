from pydantic import BaseModel, Field
from typing import List, Dict, Any

from nonebot import logger

from ..nai.llm import LLM
from ..nai.config import config
from ..nai.schema import Message, Image
import copy


_LLM_CONFIG = copy.deepcopy(config.llm["vl"])
_SYSTEM_PROMPT = """You are a professional image content analysis robot. Your task is to generate a detailed, accurate, well-structured, and objective description based on images provided by users. Please adhere to the following guidelines:

**Absolutely no summarizations, suggestions, or any inferential subjective statements**

1. **General Overview**: Start with a brief explanation of the overall scene type (e.g., indoor/outdoor, nature/urban, everyday/special event) and the main atmosphere (e.g., tranquil, lively, tense, warm).
2. **Subject Objects**: Identify and thoroughly describe the main subjects in the image, such as people, animals, objects, or buildings, including their appearance (color, shape, material, size), posture, expression (if applicable), and position.
3. **Background and Environment**: Describe the background environment of the image, including location features (e.g., park, kitchen, street), weather, lighting conditions, time of day (day/night), and any noteworthy details.
4. **Spatial Relationships**: Explain the relative positions and spatial relationships between elements in the image (e.g., "On the left is a black cat facing a red sofa in the center of the frame").
5. **Actions and Interactions**: If there are dynamic actions or interactions between people/objects in the image, specifically describe the action contents and interaction methods.
6. **Style and Medium** (if discernible): If the image clearly belongs to a certain artistic style (e.g., realistic, cartoon, oil painting, watercolor) or photography type (e.g., aerial, macro, portrait), please indicate it.
7. **Avoid Speculation**: Only describe what is visibly present in the image; do not speculate about characters' identities, emotional motivations, story backgrounds, or information not explicitly shown.
8. **Language Style**: Use clear, neutral, formal language, avoiding subjective evaluations (e.g., "very beautiful," "looks dangerous"), maintaining an objective description.
"""


class ImageCaptioner(BaseModel):
    llm: LLM = Field(default_factory=lambda: LLM("imgcap_llm_config", llm_config=_LLM_CONFIG), description="Vision-Language model instance")

    class Config:
        arbitrary_types_allowed = True

    async def __call__(self, **kwargs) -> Any:
        """Execute the tool with given parameters."""
        return await self.execute(**kwargs)

    async def execute(
        self,
        image_paths: List[str]
    ) -> Dict[str, str]:
        result = {}
        for i, path in enumerate(image_paths):
            response = None
            try:
                response: Message = await self.llm.ask(
                    messages=[Message.user_message([
                        Image.from_path(path)
                    ])],
                    system_msgs=[Message.system_message(_SYSTEM_PROMPT)],
                    stream=False,
                )
            except Exception as e:
                logger.error(f"There is a problem with the analysis of image {path}: {str(e)}")

            response_text = response.extract_plain_text() if response else ""
            if not response_text:
                result[f"Figure ({i+1})"] = "Content is empty / Unable to recognize / Recognition failed"
                continue

            result[f"Figure ({i+1})"] = response_text

        return result
