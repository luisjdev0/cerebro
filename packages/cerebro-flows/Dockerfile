# cerebro-flows API - multi-stage image, mirrors cerebro-docs's (Dockerfile).
# No model download step: cerebro-flows doesn't do retrieval, just the
# execution engine (Postgres + Redis).

# ------------------------------------------------------------------------- builder
FROM python:3.13-slim AS builder

WORKDIR /app

RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:${PATH}"

COPY pyproject.toml requirements.lock ./
COPY src ./src
COPY db ./db

# Every dependency pinned and checked against its hash (scripts/lock_python.py); the project itself
# adds nothing to them.
RUN pip install --no-cache-dir --require-hashes -r requirements.lock \
    && pip install --no-cache-dir --no-deps --no-build-isolation -e . \
    && pip check

# ------------------------------------------------------------------------- runtime
FROM python:3.13-slim AS runtime

RUN groupadd --gid 1000 cerebro-flows \
    && useradd --uid 1000 --gid cerebro-flows --create-home --shell /usr/sbin/nologin cerebro-flows

ENV PATH="/opt/venv/bin:${PATH}" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

WORKDIR /app

COPY --from=builder /opt/venv /opt/venv
COPY --from=builder /app /app

RUN chown -R cerebro-flows:cerebro-flows /app
USER cerebro-flows

EXPOSE 8020

HEALTHCHECK --interval=10s --timeout=5s --start-period=10s --retries=5 \
    CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://localhost:8020/health', timeout=3).status==200 else 1)"

CMD ["python", "-m", "cerebro_flows.main"]
