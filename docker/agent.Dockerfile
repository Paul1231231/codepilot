# Agent runtime for CodePilot. Build from the repository root:
#   docker build -f docker/agent.Dockerfile -t codepilot-agent:dev docker
FROM node:22-bookworm-slim

ARG CLAUDE_CODE_VERSION=2.1.308
ENV DEBIAN_FRONTEND=noninteractive

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        ca-certificates \
        curl \
        git \
        jq \
        python3 \
        python3-venv \
        ripgrep \
    && rm -rf /var/lib/apt/lists/*

RUN npm install -g @anthropic-ai/claude-code@${CLAUDE_CODE_VERSION} \
    && npm cache clean --force

RUN curl -LsSf https://astral.sh/uv/install.sh | env UV_INSTALL_DIR=/usr/local/bin sh

RUN useradd -m -u 10001 agent

WORKDIR /workspace