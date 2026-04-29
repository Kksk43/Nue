import os
import sys
import random
import datetime
import asyncio
import subprocess
from pathlib import Path

# ============== Native of Nonebot
import nonebot
from nonebot.params import Depends
from nonebot.adapters import Bot, Event
from nonebot.rule import to_me, regex, keyword
from nonebot.exception import FinishedException
from nonebot.params import CommandArg, EventToMe, EventPlainText
from nonebot.adapters import Message, MessageSegment
from nonebot import require, on_command, on_message, logger
from nonebot.internal.matcher.matcher import Matcher as NBMatcher
# logging.getLogger('sqlalchemy').setLevel(logging.WARNING)
logger.add(f"logs/{datetime.datetime.now().strftime('%Y%m%d%H%M%S')}.log", level="DEBUG")

# ============== Obtain configuration
from .config import config, PROJECT_ROOT

# ============== Module dependency

# ============== Independent plugins (plugins without a fixed purpose / general-purpose plugins)
require("nonebot_plugin_alconna")
require("nonebot_plugin_htmlkit")
require("nonebot_plugin_localstore")
require("nonebot_plugin_apscheduler")
import nonebot_plugin_alconna as alconna
from nonebot_plugin_apscheduler import scheduler
from apscheduler.triggers.cron import CronTrigger
from nonebot_plugin_localstore import get_plugin_cache_dir
from apscheduler.triggers.interval import IntervalTrigger

# ============== Database dependency
from . import models
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from nonebot_plugin_orm import async_scoped_session
from nonebot_plugin_orm import get_session, get_scoped_session

# ============== Service Dependency
from . import service

# ============== Tool method/tool class dependency
import time
import json
import httpx
import shutil
import asyncio
from . import utils
from .utils import process_domain_dots
tac = utils.TencentAudioConverter()

# ============== Global constant
broadcast_content = alconna.UniMessage.text(config.broadcast_string.replace('\\n', '\n'))
internal_testing_text = config.whitelist_auto_string


async def not_to_me(to_me: bool = EventToMe()):
    return not to_me

# Listen to the /help command
help_command = on_command(
    "help",
    priority=30,
    block=True
)

# Listen to incoming messages addressed to the bot
receive_message: type[NBMatcher] = on_message(
    rule=to_me(),
    priority=99,
    block=True,
)

# Listen to regular messages in group chats that mention the bot
group_receive_message: type[NBMatcher] = on_message(
    rule=not_to_me & keyword(config.bot_at_name),
    priority=99,
    block=True,
)

# Listen to the /clear command
clear_command = on_command(
    "clear",
    priority=30,
    block=True
)

# Listen to the /rate command
rate_command = on_command(
    "rate",
    priority=30,
    block=True
)

# Listen to the /reboot command (master only)
reboot_command = on_command(
    "reboot",
    priority=5,
    block=True
)

# Listen to /* commands (handle unknown commands)
unknown_cmd = on_message(
    rule=regex(r"^/"),
    priority=90,
    block=True
)


# Configuration for various scheduled tasks
async def basic_status_push():
    # If the current time is between 23:00 and 07:00, return immediately without execution
    current_hour = datetime.datetime.now().hour
    if current_hour >= 23 or current_hour < 8:
        return

    groups_id = config.broadcast_group
    users_id = []
    targets = ([alconna.Target(id, private=False, scope=alconna.SupportScope.qq_client) for id in groups_id] +
               [alconna.Target(id, private=True, scope=alconna.SupportScope.qq_client) for id in users_id])

    for tg in targets:
        await broadcast_content.send(target=tg)

    # Re-schedule the task to avoid overly precise timing that might be flagged
    try:
        scheduler.remove_job("basic_push")
    except:
        pass

    if config.broadcast_enable:
        scheduler.add_job(
            func=basic_status_push,
            trigger='cron',
            hour=config.broadcast_time,
            minute=0,
            id="basic_push",
            max_instances=1
        )

if config.broadcast_enable:
    scheduler.add_job(
        func=basic_status_push,
        trigger='cron',
        hour=config.broadcast_time,
        minute=0,
        id="basic_push",
        max_instances=1
    )

# Regular Session Recording
scheduler.add_job(
    service.nai_service.auto_save_conversations,
    trigger=IntervalTrigger(minutes=1),  # Check once every minute
    id="auto_save_conv",
    replace_existing=True
)


# Test identity verification.
# Returns True for successful verification, False for unsuccessful verification.
def testing_authentication(event: Event):
    if not config.whitelist_enable:  # Disable test verification
        return True

    group_id = str(event.group_id) if event and hasattr(event, 'group_id') else None
    user_id = str(event.user_id) if event and hasattr(event, 'user_id') else None

    if user_id == str(config.master):
        return True

    if not group_id and not user_id:
        return False

    available_groups_id = config.whitelist_group
    available_users_id = config.whitelist_person

    if group_id and group_id not in available_groups_id:
        return False

    if user_id and user_id not in available_users_id:
        return False

    return True


@help_command.handle()
async def handle_help(event: Event):
    """Handling the /help command"""
    if not testing_authentication(event):
        await alconna.UniMessage.text(internal_testing_text).finish(reply_to=True)
        return

    help_text = (
        "Menu\n"
        "/help - Display this menu information.\n"
        "/clear - Clear the chat context of private messages\n"
        "/rate - Rate the current context content (from 1 to 5 points)\n"
        "/reboot - Restart the bot (master only)"
    )

    # Message acquisition target adapter
    target = alconna.get_target()
    help_text = process_domain_dots(help_text)
    await alconna.UniMessage.text(help_text).finish(reply_to=not target.private)

@receive_message.handle()
async def handle_message(bot: Bot, event: Event):
    """Process the received messages"""
    if not testing_authentication(event):
        await alconna.UniMessage.text(internal_testing_text).finish(reply_to=True)
        return

    # Message acquisition target adapter
    target = alconna.get_target()

    # Mutually exclusive tasks to prevent multiple inquiries at the same time
    openid = event.get_user_id()
    try:
        await utils.global_redis_lock.run_exclusive(
            lock_key=f"user_task_lock:{openid}",
            coro_func=service.reply_user_message,
            bot=bot,
            event=event,
            matcher=receive_message
        )
    except RuntimeError as e:
        await alconna.UniMessage.text("The questions were asked too quickly, overwhelming the nue's brain.😐").finish(reply_to=not target.private)

@group_receive_message.handle()
async def handle_group_message(bot: Bot, event: Event):
    """Process the received group chat messages"""
    # Message acquisition target adapter
    if not testing_authentication(event):
        await alconna.UniMessage.text(internal_testing_text).finish(reply_to=True)
        return

    # Mutually exclusive tasks to prevent multiple inquiries at the same time
    openid = event.get_user_id()
    try:
        await utils.global_redis_lock.run_exclusive(
            lock_key=f"user_task_lock:{openid}",
            coro_func=service.reply_user_message,
            bot=bot,
            event=event,
            matcher=group_receive_message
        )
    except RuntimeError as e:
        await alconna.UniMessage.text("The questions were asked too quickly, overwhelming the nue's brain.😐").finish(reply_to=True)

@clear_command.handle()
async def handle_clear(bot: Bot, event: Event):
    """Handle /clear command"""
    if not testing_authentication(event):
        await alconna.UniMessage.text(internal_testing_text).finish(reply_to=True)
        return

    # Message acquisition target adapter
    target = alconna.get_target()
    openid = event.get_user_id()

    session = get_scoped_session()
    user = await session.scalar(select(models.User).where(models.User.openid == openid))
    if not user or not user.qqid:
        await session.commit()
        await service.UserService.add_user(openid)

    await service.nai_service.clear_conversation(openid)

    await alconna.UniMessage.text("I've forgotten what you just said!").finish(reply_to=not target.private)

@rate_command.handle()
async def handle_rate(bot: Bot, event: Event, args: Message = CommandArg()):
    """Handle /rate command"""
    if not testing_authentication(event):
        await alconna.UniMessage.text(internal_testing_text).finish(reply_to=True)
        return

    # Message acquisition target adapter
    target = alconna.get_target()
    openid = event.get_user_id()

    res = await service.user_rating(openid, args.extract_plain_text().strip())
    await alconna.UniMessage.text(res).finish(reply_to=not target.private)

@reboot_command.handle()
async def handle_reboot(bot: Bot, event: Event):
    """Handle /reboot command - master only bot restart"""
    # Master-only authentication
    if event.get_user_id() != str(config.master):
        await alconna.UniMessage.text("Permission denied: Master only").finish(reply_to=True)
        return

    # Get current process PID
    current_pid = os.getpid()

    # Get the path to bot.py
    bot_path = str(PROJECT_ROOT / "bot.py")
    reboot_utils_path = str(Path(__file__).parent.resolve() / "utils/reboot_utils.py")

    # Send confirmation message
    await alconna.UniMessage.text("See you later my master.").send()

    # Spawn the reboot helper subprocess
    # This subprocess will terminate the parent and start a new bot
    subprocess.Popen(
        [sys.executable, reboot_utils_path, "--parent-pid", str(current_pid), "--bot-path", bot_path],
        start_new_session=True
    )

@unknown_cmd.handle()
async def handle_unknown_cmd(bot: Bot, event: Event):
    if not testing_authentication(event):
        await alconna.UniMessage.text(internal_testing_text).finish(reply_to=True)
        return

    # Message acquisition target adapter
    target = alconna.get_target()
    msg_text = alconna.UniMessage.of(event.get_message(), bot).extract_plain_text()
    await alconna.UniMessage.text(f"What does the command `{msg_text}` mean?").finish(reply_to=not target.private)
