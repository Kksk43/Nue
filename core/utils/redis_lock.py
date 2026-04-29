import uuid
from ..extensions import get_redis


class RedisLock:
    def __init__(self, lock_timeout: int = 30):
        """
        :param lock_timeout: Lock auto-expiration time (in seconds), to prevent deadlocks.
        """
        self.lock_timeout = lock_timeout

    async def run_exclusive(self, lock_key: str, coro_func, *args, **kwargs):
        """
        Execute an asynchronous task for the given lock_key, ensuring that only one instance runs at a time.
        If another task is already running, raise an exception or return None (customizable behavior).

        Example:
            await locker.run_exclusive("user123", my_task, "hello", timeout=5)
        """
        redis_client = await get_redis()
        # lock_key = f"user_task_lock:{user_id}"
        lock_value = str(uuid.uuid4())

        # Attempt to acquire the lock (NX + EX)
        acquired = await redis_client.set(
            lock_key, lock_value,
            ex=self.lock_timeout,
            nx=True
        )

        if not acquired:
            # Optional: raise an exception or return None
            raise RuntimeError(f"Task {lock_key} is already running. Please try again later.")

        try:
            # Execute the user-provided task
            return await coro_func(*args, **kwargs)
        finally:
            # Safely release the lock (Lua script ensures only the lock holder can delete it)
            await self._release_lock(lock_key, lock_value)

    async def _release_lock(self, lock_key: str, lock_value: str):
        script = """
        if redis.call("GET", KEYS[1]) == ARGV[1] then
            return redis.call("DEL", KEYS[1])
        else
            return 0
        end
        """
        redis_client = await get_redis()
        await redis_client.eval(script, 1, lock_key, lock_value)

global_redis_lock = RedisLock()
