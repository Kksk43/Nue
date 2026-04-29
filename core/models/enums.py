from enum import Enum

class SenderType(str, Enum):
    USER = "USER"
    AI = "AI"

class MessageType(str, Enum):
    TEXT = "TEXT"
    IMAGE = "IMAGE"
    AUDIO = "AUDIO"
    VIDEO = "VIDEO"
    FILE = "FILE"
    VOICE = "VOICE"
