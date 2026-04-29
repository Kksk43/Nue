# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

Nue is a NoneBot2 chatbot for QQ (using OneBot V11 adapter) powered by LLMs (Qwen models from Alibaba Dashscope). The bot processes user messages, can use tools, supports multimodal input (text, images, audio, video), and maintains conversation history in PostgreSQL.

## Development Commands

### Running the Bot
```bash
source .venv/bin/activate
python bot.py
```

### Installing Dependencies
```bash
pip install -r requirements.txt
```

### Using VS Code Debugger
The project has a launch configuration in `.vscode/launch.json`. Use F5 to start debugging.

## Architecture

### Core Components

**Entry Point**: `bot.py` - Initializes NoneBot2, registers adapters, loads plugins from `pyproject.toml`

**Main Plugin**: `core/` - The primary plugin containing:
- `main.py` - Message handlers and matchers (`/help`, `/clear`, `/rate`, `/reboot`, incoming messages)
- `config.py` - Pydantic-based plugin configuration (whitelist, broadcast, bot mentions)
- `extensions.py` - Redis connection singleton (`get_redis()`)

### Agent System (`core/nai/`)

The agent system is the core AI interaction layer:

- **`agent/base.py`** - `BaseAgent` abstract class with `run()` → `step()` → `think()` → `act()` flow
  - Manages `Memory` (message history with max_messages limit)
  - Executes tools via `ToolCollection`
  - Handles streaming output via `asyncio.Queue`
  - States: `IDLE`, `RUNNING`, `FINISHED`, `ERROR`
  - Has duplicate detection for stuck states

- **`agent/manager.py`** - `AgentManager` singleton that manages one agent per `openid` (user ID)

- **`nai_agents/nb_agent.py`** - `NBAgent` extends `BaseAgent` with NoneBot-specific behavior:
  - Automatically switches to vision model (`qwen3-vl-plus`) when images are present
  - Sets state to `FINISHED` when no tools are called

- **`service/nai_service.py`** - Key service functions:
  - `get_nb_agent(openid)` - Gets or creates agent for user, loads conversation history from DB
  - `get_messages_from_db(conversation_id)` - Converts DB entities to `nai.schema.Message` objects
  - `put_messages_to_db()` - Saves agent messages to PostgreSQL
  - `auto_save_conversations()` - Scheduled task that saves conversations every minute
  - `clear_conversation()` - Ends conversation and cleans up Redis/agent

### Tool/Function Calling System (`core/nai/tool/`)

Tools are registered and made available to agents:

- **`base.py`** - `BaseTool` abstract class, `ToolResult` for returning data
- **`collection.py`** - `ToolCollection` holds tool map and handles execution
- **`registration.py`** - `nai_tool_registry` - Tool registry singleton
- **`nai_tools/`** - Concrete tool implementations:
  - `QuestionClassifier` - Classifies user questions (used as default tool)

**Adding a new tool**: Create a class in `nai_tools/` that extends `BaseTool`, import it in `service/reply_service.py`, and add to `BASE_TOOLS`.

### Message Schema (`core/nai/schema.py`)

Custom message format independent of adapters:

- **`Segment`** - Base class for message segments
- **`Text`**, **`Image`**, **`Audio`**, **`Video`** - Segment types
- **`Message`** - Container with `role` (SYSTEM/USER/ASSISTANT/TOOL), `content` (List[Segment]), `tool_calls`
- **`Memory`** - Manages message history with `max_messages` and tracking (`au_message_count`, `history_message_count`)

Messages convert to/from OpenAI format via `to_openai_format()` and `from_alconna()`.

### Message Flow

1. User message → `main.py` matcher (`receive_message` or `group_receive_message`)
2. `service/reply_service.py:reply_user_message()`:
   - Get/create User, Conversation entities
   - Handle multimedia attachments (save to `data/users_media/{openid}/`)
   - Caption images via `ImageCaptioner`
   - Transcribe audio via `STT` utility
3. Get/create `NBAgent` via `service.nai_service.get_nb_agent()`
4. Run agent: `agent.run()` - agent thinks, calls tools, streams output to queue
5. `reply_from_queue_with_nai_schema()` consumes queue and sends responses to user
6. Agent task completes, cleanup happens

### Database Layer (`core/models/`)

PostgreSQL + SQLAlchemy ORM models:

- **`User`** - User data with `openid` (QQ ID)
- **`Conversation`** - Links User to conversation with system_prompt, available_tools
- **`Message`** - Conversation message with `sequence_number`, `sender_type` (USER/AI)
- **`MessageContent`** - JSON content of messages (list of segment dicts)
- **`FunctionCall`** - Tool/function calls made by AI messages

### Redis Usage

Used for caching and transient state:
- `active_users` - Sorted set of active users (by timestamp)
- `active_conv:{openid}` - Hash with conversation metadata
- `{openid}_msg_ct` - Last message count saved
- `rate:{openid}` - Pending ratings for messages
- `content_with_rag_img:{openid}` - Message content with RAG image references

### Configuration

**Plugin Config** (`core/config.py`):
- `bot_at_name` - String for bot mentions (default: `@nue`)
- `master` - Master user ID
- `whitelist_enable`, `whitelist_group`, `whitelist_person` - Access control
- `broadcast_enable`, `broadcast_string`, `broadcast_group`, `broadcast_time` - Scheduled messages

**NAI Config** (`.env` or `.env.prod`, loaded in `core/nai/config.py`):
- `LLM` - Default LLM config (model, base_url, api_key, max_tokens, temperature)
- `LLM__VL` - Vision-language model config
- `LLM__VLA` - Video-language-audio model config
- Database and Redis connection strings

### Logging

Logs are written to `logs/` with timestamp filenames. Log level controlled by `LOG_LEVEL` env var.

### Utils (`core/utils/`)

- **`redis_lock.py`** - `global_redis_lock` for mutual exclusion of user tasks
- **`string_utils.py`** - `stream_split_and_extract()` - Processes markdown and extracts resources
- **`stt_utils.py`** - `STT` - Speech-to-text
- **`image_captioner_utils.py`** - `ImageCaptioner` - Image to text description
- **`markdown_utils.py`** - `md_render` - Markdown to image rendering
- **`webpage_utils.py`** - Web page fetching
- **`file_utils.py`** - File handling for media attachments
- **`task_scheduler.py`** - `delayed_scheduler` - Delayed task execution
- **`audio_converter.py`** - `TencentAudioConverter` - Audio format conversion
