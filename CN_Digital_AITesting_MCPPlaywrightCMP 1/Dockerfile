FROM mcr.microsoft.com/playwright/python:v1.52.0-noble AS builder
WORKDIR /app
ENV TZ=Asia/Shanghai
RUN ln -snf /usr/share/zoneinfo/$TZ /etc/localtime && echo $TZ > /etc/timezone

COPY pyproject.toml .
RUN pip install --no-cache-dir uv
COPY . .
EXPOSE 8000
RUN uv venv .venv
RUN uv pip install openai
RUN uv pip install playwright
RUN uv pip install -e .
RUN uv sync



CMD ["uv", "run", "main_fast_api.py"]