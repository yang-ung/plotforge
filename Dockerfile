FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PLOTFORGE_WORKSPACE_JSON=/app/plotforge/data/demo_workspace.json

WORKDIR /app

COPY pyproject.toml README.md ./
COPY plotforge ./plotforge

RUN python -m pip install --upgrade pip && \
    pip install .

EXPOSE 8000

CMD ["uvicorn", "plotforge.app:app", "--host", "0.0.0.0", "--port", "8000"]
