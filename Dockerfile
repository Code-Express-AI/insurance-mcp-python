# The MCP server as a container image. It runs on AWS Lambda, and on your own machine.
#
# Build it:  docker buildx build --provenance=false -t insurance-mcp .
# (--provenance=false leaves out build details that Lambda can't read.)
#
# Only the server goes in. The database tools, which connect as the admin role,
# and .env stay out: .dockerignore lists what Docker may copy.

# Stage 1: install the packages and download the embedding model.
FROM python:3.14-slim AS build
COPY --from=ghcr.io/astral-sh/uv:0.13.6 /uv /bin/
WORKDIR /app

# Compile to bytecode now, so the server starts faster. Use the image's Python.
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never

# The libraries first, then the model, then our code. Docker reuses every step
# above the first change, so a code change doesn't download them all again.
COPY pyproject.toml uv.lock ./
COPY server/pyproject.toml server/
COPY database/pyproject.toml database/
RUN uv sync --locked --package insurance-mcp --no-dev --no-install-workspace

# The server never downloads the model itself, so it has to be in the image.
COPY server/src/insurance_mcp/embeddings.py server/src/insurance_mcp/
RUN PYTHONPATH=server/src .venv/bin/python -c "from insurance_mcp.embeddings import load_model; load_model()"

COPY server/ server/
RUN uv sync --locked --package insurance-mcp --no-dev

# Some of the downloaded files are readable only by root, who won't run the server.
RUN chmod -R a+rX /app

# Stage 2: the image that runs. It has no uv and no download leftovers.
FROM python:3.14-slim
WORKDIR /app

# Lambda starts this adapter next to our server. It turns each Lambda event into
# an ordinary HTTP request. Anywhere else, nothing starts it.
COPY --from=public.ecr.aws/awsguru/aws-lambda-adapter:1.1.0 /lambda-adapter /opt/extensions/lambda-adapter

COPY --from=build /app /app

# 0.0.0.0: a container has to listen beyond itself, or nothing can reach it.
# The server then refuses to start with the example token (settings.py).
ENV HOST=0.0.0.0 PORT=8000
# Where the adapter finds the server, and how it knows the server is ready.
ENV AWS_LWA_HOST=127.0.0.1 AWS_LWA_PORT=8000 AWS_LWA_READINESS_CHECK_PATH=/health
# Print log lines straight away.
ENV PYTHONUNBUFFERED=1

# Not root. Lambda ignores this and uses its own limited user.
USER nobody

CMD [".venv/bin/python", "-m", "insurance_mcp.main"]
