# One image for the API, worker, cleanup and migrations. See deploy/README.md.
# x86-64 only: the isolation of PDF processing (app/tools/isolation.py) supports nothing else.

FROM python:3.12.16-slim-trixie@sha256:df5f432ededef71dda688441d1e57f631b2427541ac6cce5cf65da41745d3f76 AS base
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1 PIP_ROOT_USER_ACTION=ignore

# A fixed number, because the secret files on the server must belong to it. The folders are the
# only ones the services write to; volumes mounted there take over their owner and mode.
RUN groupadd --gid 10001 toolnest \
    && useradd --uid 10001 --gid 10001 --no-create-home --home-dir /nonexistent --shell /usr/sbin/nologin toolnest \
    && install -d -m 0755 /var/lib/toolnest \
    && install -d -m 0700 -o 10001 -g 10001 /var/lib/toolnest/storage /var/lib/toolnest/work /var/lib/toolnest/uploads

WORKDIR /opt/toolnest/backend
COPY requirements.lock ./
# Prebuilt packages with known hashes only, so no code of a package runs during the build.
RUN python -m pip install --require-hashes --only-binary :all: --no-deps -r requirements.lock \
    && python -m pip check

COPY alembic.ini ./
COPY migrations ./migrations
COPY app ./app
# The program belongs to root, so the service user can read but not change it.
RUN chmod -R u=rwX,go=rX . && python -m compileall -q app migrations
USER 10001:10001


# The test suites on top of exactly the image that runs in production. Never deployed.
FROM base AS test
USER root
COPY requirements-dev.lock pyproject.toml .env.example ./
RUN python -m pip install --require-hashes --only-binary :all: --no-deps -r requirements-dev.lock \
    && python -m pip check
COPY tests ./tests
RUN chmod -R u=rwX,go=rX .
USER 10001:10001


# Last, so that a build without a target can never produce the test image.
FROM base AS runtime
CMD ["python", "-m", "uvicorn", "app.main:create_app", "--factory", "--no-server-header", "--host", "0.0.0.0", "--port", "8000"]
