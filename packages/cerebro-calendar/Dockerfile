# cerebro-calendar API - multi-stage image, the same as cerebro-planner's.
#
# Stage 1 installs the project (editable, so `cerebro_calendar.db.PACKAGE_ROOT` keeps resolving to
# /app in the runtime image too) into an isolated venv; stage 2 copies only the venv, source and
# migrations into a clean image and drops to a non-root user.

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

RUN groupadd --gid 1000 cerebro-calendar \
    && useradd --uid 1000 --gid cerebro-calendar --create-home --shell /usr/sbin/nologin cerebro-calendar

ENV PATH="/opt/venv/bin:${PATH}" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

WORKDIR /app

COPY --from=builder /opt/venv /opt/venv
# Owner set while copying: a later `chown -R` would store the files a second time, in its own layer.
COPY --from=builder --chown=cerebro-calendar:cerebro-calendar /app /app
USER cerebro-calendar

EXPOSE 8070

HEALTHCHECK --interval=30s --timeout=5s --start-period=60s --start-interval=2s --retries=3 \
    CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://localhost:8070/health', timeout=3).status==200 else 1)"

CMD ["python", "-m", "cerebro_calendar.main"]
