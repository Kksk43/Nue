FROM python:3.13-slim AS builder

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

# Use Alibaba Cloud Debian Bookworm repositories (aligned with python:3.13-slim)
RUN echo "deb https://mirrors.aliyun.com/debian/ bookworm main non-free non-free-firmware" > /etc/apt/sources.list && \
    echo "deb https://mirrors.aliyun.com/debian-security bookworm-security main non-free non-free-firmware" >> /etc/apt/sources.list && \
    echo "deb https://mirrors.aliyun.com/debian/ bookworm-updates main non-free non-free-firmware" >> /etc/apt/sources.list

# Install build dependencies
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    && rm -rf /var/lib/apt/lists/*

# Configure pip to use Alibaba Cloud mirror
RUN mkdir -p /etc && \
    printf "[global]\nindex-url = https://mirrors.aliyun.com/pypi/simple/\ntrusted-host = mirrors.aliyun.com\n" > /etc/pip.conf

WORKDIR /build
COPY requirements.txt .

# Pre-compile wheels (including extra plugins)
RUN pip wheel --no-cache-dir -r requirements.txt -w /wheels && \
    pip wheel --no-cache-dir "nonebot-plugin-orm[postgresql]" -w /wheels


# ==================== Runtime Stage ====================
FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    LANG=C.UTF-8 \
    LC_ALL=C.UTF-8 \
    PLAYWRIGHT_BROWSERS_PATH=/ms-playwright \
    NPM_CONFIG_REGISTRY=https://registry.npmmirror.com \
    NVM_NODEJS_ORG_MIRROR=https://npmmirror.com/mirrors/node

# Alibaba Cloud Debian Bookworm repositories
RUN echo "deb https://mirrors.aliyun.com/debian/ bookworm main non-free non-free-firmware" > /etc/apt/sources.list && \
    echo "deb https://mirrors.aliyun.com/debian-security bookworm-security main non-free non-free-firmware" >> /etc/apt/sources.list && \
    echo "deb https://mirrors.aliyun.com/debian/ bookworm-updates main non-free non-free-firmware" >> /etc/apt/sources.list

# Install system runtime dependencies
RUN apt-get update && apt-get install -y --no-install-recommends \
    # Python / Bot runtime dependencies
    ffmpeg \
    netcat-traditional \
    iputils-ping \
    postgresql-client \
    ca-certificates \
    curl \
    gnupg \
    # Tmux & utilities
    tmux procps less vim-tiny \
    # Playwright Chromium dependencies
    fonts-liberation \
    libnss3 \
    libatk-bridge2.0-0 \
    libgtk-3-0 \
    libgbm1 \
    libasound2 \
    libx11-xcb1 \
    libxcomposite1 \
    libxdamage1 \
    libxrandr2 \
    libxshmfence1 \
    libxkbcommon0 \
    libpangocairo-1.0-0 \
    libcups2 \
    libdrm2 \
    && rm -rf /var/lib/apt/lists/*

# Add NodeSource GPG key and configure repository (Node.js 20 for Bookworm)
COPY nodesource-repo.gpg.key /tmp/nodesource-repo.gpg.key
RUN gpg --dearmor < /tmp/nodesource-repo.gpg.key > /usr/share/keyrings/nodesource.gpg && \
    echo "deb [signed-by=/usr/share/keyrings/nodesource.gpg] https://deb.nodesource.com/node_20.x bookworm main" > /etc/apt/sources.list.d/nodesource.list

# Install Node.js 20
RUN apt-get update && apt-get install -y --no-install-recommends nodejs \
    && rm -rf /var/lib/apt/lists/*

# Configure pip to use Alibaba Cloud mirror
RUN mkdir -p /etc && \
    printf "[global]\nindex-url = https://mirrors.aliyun.com/pypi/simple/\ntrusted-host = mirrors.aliyun.com\n" > /etc/pip.conf

# Copy pre-compiled wheels from builder stage and install
COPY --from=builder /wheels /wheels
COPY requirements.txt /tmp/requirements.txt

RUN pip install --no-cache-dir --no-index --find-links=/wheels -r /tmp/requirements.txt && \
    pip install --no-cache-dir --no-index --find-links=/wheels "nonebot-plugin-orm[postgresql]" && \
    rm -rf /wheels /tmp/requirements.txt

# Install Playwright Chromium
RUN python -m playwright install chromium

# Globally install Claude Code CLI tools
RUN npm install -g @anthropic-ai/claude-code @musistudio/claude-code-router && \
    npm cache clean --force