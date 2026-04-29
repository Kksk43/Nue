from pydantic import BaseModel, Field
from typing import Type, List, ClassVar, Dict, Union

import json
from nonebot import logger

from ..nai.tool import BaseTool, ToolResult
from ..nai.llm import LLM
from ..nai.config import config
from ..nai.schema import Message, Text
import copy


_NAME = "question_classifier"
_DESCRIPTION = """A tool for classifying user questions, capable of assigning questions to predefined categories."""
_LLM_CONFIG = copy.deepcopy(config.llm["default"])


class ClassifierParams(BaseModel):
    questions: List[str] = Field(description="List of questions to be classified.")
    categories: List[str] = Field(description="List of available classification categories for all questions (one categories to all questions).")


class QuestionClassifier(BaseTool):
    name: str = _NAME
    description: str = _DESCRIPTION
    parameters: ClassVar[Type[ClassifierParams]] = ClassifierParams
    llm: LLM = Field(
        default_factory=lambda: LLM("classifier_llm_config", llm_config=_LLM_CONFIG),
        description="Language model instance"
    )
    
    # Classification prompt template
    CLASSIFICATION_PROMPT: str = """Please classify the following user question into the most appropriate category.

Available categories:
{categories}

User question:
{question}

Please return only the name of the best-matching category, without any additional explanation."""

    async def execute(
        self,
        questions: List[str],
        categories: List[str]
    ) -> ToolResult:
        """
        Perform question classification
        
        Args:
            questions: List of questions to classify
            categories: Optional list of classification categories

        Returns:
            A dictionary containing the classification results (Question - Categorie items).
        """
        if categories is None:
            return [{"question": question, "category": "unknown"} for question in questions]

        result = {}
        categories_str = "\n".join([f"- {cat}" for cat in categories])
        categories_lower = [cat.lower() for cat in categories]

        for question in questions:
            category = "unknown"
            
            try:
                # Construct classification prompt
                prompt = self.CLASSIFICATION_PROMPT.format(
                    categories=categories_str,
                    question=question
                )

                # Invoke LLM for classification
                response: Message = await self.llm.ask(
                    messages=[Message.user_message([Text(text=prompt)])],
                    stream=False
                )

                response_text = response.extract_plain_text().strip().lower()
                
                # Match the returned category
                for cat_lower, cat in zip(categories_lower, categories):
                    if cat_lower == response_text:
                        category = cat
                        break
                else:
                    # If no match is found, use 'unknown'
                    category = "unknown"
                    
                logger.info(f"Question classified: '{question[:50]}...' -> {category}")

            except Exception as e:
                logger.error(f"Error classifying question '{question[:50]}...': {str(e)}")
                category = "unknown"
            
            result[question] = category
        
        return ToolResult.create(output=json.dumps(result, indent=2, ensure_ascii=False))


from ..nai.tool import nai_tool_registry
import nonebot
nb_driver = nonebot.get_driver()
@nb_driver.on_startup
async def startup():
    await nai_tool_registry.register(_NAME, QuestionClassifier)
