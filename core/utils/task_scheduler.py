import asyncio
import datetime
from apscheduler.job import Job
from typing import Dict, Optional, Tuple, Callable, Any

from nonebot import require
require("nonebot_plugin_apscheduler")

from nonebot import logger
from nonebot_plugin_apscheduler import scheduler


class DelayedTaskManager:
    def __init__(self, scheduler, default_delay=300):
        self.scheduler = scheduler
        self.default_delay = default_delay
        self.jobs: Dict[str, Job] = {}
        self.lock = asyncio.Lock()

    async def _execute_task(self, key: str, func: Callable, args: Tuple, kwargs: Dict):
        try:
            if asyncio.iscoroutinefunction(func):
                result = await func(*args, **kwargs)
            else:
                result = func(*args, **kwargs)

            async with self.lock:
                self.jobs.pop(key, None)  # Clearing the records

            logger.info(f"✅ Task {key} has been successfully executed, result: {result}")

        except Exception as e:
            logger.error(f"❌ Task {key} execution failed: {e}")
            raise

    async def schedule(
        self,
        key: str,
        func: Callable,
        func_args: Tuple[Any, ...] = (),
        func_kwargs: Optional[Dict[str, Any]] = None,
        delay_seconds: Optional[int] = None
    ):
        delay = delay_seconds if delay_seconds is not None else self.default_delay

        async with self.lock:
            new_job = self.scheduler.add_job(
                self._execute_task,
                'date',
                args=[key, func, func_args, func_kwargs],
                next_run_time=datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(seconds=delay),
                id=f"task_{key}",
                replace_existing=True
            )
            self.jobs[key] = new_job
            logger.info(f"🕒 {key} has been scheduled to execute in {delay} seconds.")

    async def cancel(self, key: str):
        async with self.lock:
            if key in self.jobs:
                job = self.jobs.pop(key)
                if self.scheduler.get_job(job.id) is not None:
                    self.scheduler.remove_job(job.id)
                    logger.info(f"🛑 The task for {key} has been cancelled.")


delayed_scheduler = DelayedTaskManager(scheduler)  # Delayed Task Manager
