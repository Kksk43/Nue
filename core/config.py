from pathlib import Path
from nonebot import get_plugin_config
from pydantic import BaseModel


def get_project_root(current_path: Path, marker="pyproject.toml") -> Path:
    """Get the project root directory"""
    for parent in [current_path, *current_path.parents]:
        if (parent / marker).exists():
            return parent
    raise FileNotFoundError(f"Project root marker '{marker}' not found")


PROJECT_ROOT = get_project_root(Path(__file__).resolve())


class Config(BaseModel):
    """Plugin Config Here"""

    bot_at_name: str = "@nue"
    """The string used when the bot is mentioned."""

    master: str = "10000"
    """Master's id"""

    main_adapter: str = "OneBot"
    """Specifies the primary adapter to use."""

    redis_host: str = "127.0.0.1"
    """The host address of the Redis service."""

    redis_port: int = 6379
    """The port number of the Redis service."""

    whitelist_enable: bool = False
    """Enables or disables the whitelist feature."""

    whitelist_auto_string: str = "Auto-reply: The robot is in internal testing stage."
    """The auto-reply message shown when whitelist is enabled (e.g., 'Auto-reply: Bot is in internal testing')."""

    whitelist_group: list = None
    """List of whitelisted group IDs."""

    whitelist_person: list = None
    """List of whitelisted user IDs."""

    broadcast_enable: bool = False
    """Enables or disables the broadcast feature."""

    broadcast_string: str = "Broadcast message (test)"
    """The message content for scheduled broadcasts (e.g., 'Broadcast message (test)')."""

    broadcast_group: list = None
    """List of group IDs to receive scheduled broadcasts."""

    broadcast_time: str = "9"
    """The time (hour) at which scheduled broadcasts are sent."""


config = get_plugin_config(Config)
