#!/usr/bin/env python3
"""Helper script for rebooting the bot.

This script runs in a subprocess to safely terminate the old bot process
and start a new bot instance.
"""
import argparse
import os
import sys
import time
import logging

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)


def parse_args():
    """Parse command-line arguments."""
    parser = argparse.ArgumentParser(description='Helper script for bot reboot')
    parser.add_argument('--parent-pid', type=int, required=True,
                        help='PID of the parent bot process to terminate')
    parser.add_argument('--bot-path', type=str, required=True,
                        help='Path to the bot.py script to execute after restart')
    return parser.parse_args()


def main():
    """Main function for the reboot helper."""
    args = parse_args()
    parent_pid = args.parent_pid
    bot_path = args.bot_path

    logger.info(f"Starting reboot process - Parent PID: {parent_pid}, Bot path: {bot_path}")

    # Verify the bot.py file exists
    if not os.path.isfile(bot_path):
        logger.error(f"Bot script not found at: {bot_path}")
        sys.exit(1)

    # Step 1: Send SIGTERM to the parent process
    try:
        os.kill(parent_pid, 15)  # 15 = SIGTERM
        logger.info(f"Sent SIGTERM to parent process {parent_pid}")
    except ProcessLookupError:
        logger.warning(f"Parent process {parent_pid} not found, may have already exited")
    except PermissionError:
        logger.error(f"Permission denied to terminate process {parent_pid}")
        sys.exit(1)

    # Step 2: Wait for the parent process to exit
    # Poll /proc/{pid} on Linux to check if process is running
    timeout = 60  # Maximum 60 seconds to wait
    start_time = time.time()
    exited = False

    while time.time() - start_time < timeout:
        try:
            # Check if process exists by sending signal 0
            os.kill(parent_pid, 0)
            # Process still exists, wait a bit
            time.sleep(0.2)
        except ProcessLookupError:
            # Process no longer exists
            logger.info(f"Parent process {parent_pid} has exited")
            exited = True
            break
        except PermissionError:
            # Process exists but we don't have permission - treat as still running
            time.sleep(0.2)

    if not exited:
        logger.warning(f"Parent process {parent_pid} did not exit within {timeout} seconds, proceeding anyway")

    # Step 3: Launch the new bot
    logger.info(f"Launching new bot: {bot_path}")
    python_exec = sys.executable
    args_to_pass = [python_exec, bot_path]

    # Execute the new bot, replacing current process
    os.execv(python_exec, args_to_pass)


if __name__ == "__main__":
    main()
