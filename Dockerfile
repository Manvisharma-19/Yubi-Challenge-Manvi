# Pinned base image for reproducible builds
FROM python:3.12.7-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONHASHSEED=0 \
    PYTHONPATH=/app/src

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY pyproject.toml ./
COPY src ./src
COPY tests ./tests
COPY data ./data

# The image only builds if the full test suite passes
RUN python -m pytest -q -p no:cacheprovider

CMD ["python", "-m", "bondengine", "run"]
