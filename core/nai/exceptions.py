class ToolError(Exception):
    """Raised when a tool encounters an error."""

    def __init__(self, message):
        self.message = message


class NaiError(Exception):
    """Base exception for all Nai errors"""


class TokenLimitExceeded(NaiError):
    """Exception raised when the token limit is exceeded"""
