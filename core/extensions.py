import asyncio
import redis.asyncio as redis
from typing import Optional

import nonebot
from .config import config, PROJECT_ROOT

from nonebot import require
require("nonebot_plugin_alconna")
import nonebot_plugin_alconna as alconna


# Global variables
_redis_pool: Optional[redis.ConnectionPool] = None
_redis_client: Optional[redis.Redis] = None
_init_lock = asyncio.Lock()

async def init_redis_pool(
    host: str = "localhost",
    port: int = 6379,
    db: int = 0,
    max_connections: int = 10,
    decode_responses: bool = True,
) -> redis.Redis:
    """
    Initialize Redis connection pool (thread-safe)
    """
    global _redis_pool, _redis_client
    
    # Use a lock to prevent concurrent initialization
    async with _init_lock:
        if _redis_pool is not None:
            return _redis_client
        
        try:
            _redis_pool = redis.ConnectionPool(
                host=host,
                port=port,
                db=db,
                max_connections=max_connections,
                decode_responses=decode_responses,
            )
            _redis_client = redis.Redis(connection_pool=_redis_pool)
            
            # Test the connection
            await _redis_client.ping()
            
        except Exception as e:
            # Clean up resources if initialization fails
            if _redis_client:
                await _redis_client.aclose()
            if _redis_pool:
                await _redis_pool.disconnect()
            _redis_pool = None
            _redis_client = None
            raise RuntimeError(f"Failed to initialize Redis pool: {e}")
    
    return _redis_client

async def get_redis() -> redis.Redis:
    """
    Get Redis client instance
    """
    if _redis_client is None:
        raise RuntimeError("Redis pool not initialized. Call init_redis_pool() first.")
    return _redis_client

async def close_redis_pool():
    """
    Close Redis connection pool
    """
    global _redis_pool, _redis_client
    
    async with _init_lock:
        if _redis_client:
            try:
                await _redis_client.aclose()
            except Exception:
                pass  # Ignore exceptions during closing
            finally:
                _redis_client = None
        
        if _redis_pool:
            try:
                await _redis_pool.disconnect()
            except Exception:
                pass
            finally:
                _redis_pool = None


nb_driver = nonebot.get_driver()
@nb_driver.on_startup
async def startup():
    await init_redis_pool(
        host=config.redis_host,
        port=config.redis_port,
        db=0,
        max_connections=10,
        decode_responses=True,
    )

@nb_driver.on_shutdown
async def shutdown():
    await close_redis_pool()

@nb_driver.on_bot_connect
async def on_connect():
    master_target = alconna.Target(id=config.master, private=True, scope=alconna.SupportScope.qq_client)
    await alconna.UniMessage.text("Hi my master.").send(target=master_target)

@nb_driver.on_bot_disconnect
async def on_disconnect():
    pass
