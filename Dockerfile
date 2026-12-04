# The factory itself, for running the pipeline without setting up Python, Harbor and
# Claude Code by hand. Harbor starts task containers through the host's Docker, so run it
# with the socket mounted and the checkout at the same path (see `make docker-replay`).
FROM mirror.gcr.io/library/python:3.12-slim

RUN apt-get update \
 && apt-get install -y --no-install-recommends git make ca-certificates curl gnupg docker-cli nodejs npm \
 && rm -rf /var/lib/apt/lists/*

# Claude Code: only needed for live generation; --replay never calls it.
RUN npm install -g @anthropic-ai/claude-code && npm cache clean --force

WORKDIR /factory
COPY pyproject.toml README.md ./
COPY acf/ acf/
RUN pip install --no-cache-dir -e '.[harbor,dev]'

ENV PYTHONUNBUFFERED=1
CMD ["python", "-m", "acf", "--help"]
