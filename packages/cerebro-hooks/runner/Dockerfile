# cerebro-hooks runner - where command hooks run. Apart from the API on purpose: no cerebro code,
# no database credentials, no tokens. The hardening (read-only root, no capabilities, its own
# network, limits) is set in compose.yaml.
FROM debian:trixie-slim

# The tools a scheduled command is expected to find.
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        bash ca-certificates curl git gzip jq openssh-client python3 rsync tzdata unzip wget zip \
    && rm -rf /var/lib/apt/lists/*

# No set-uid programs: nothing in here can change user.
RUN find / -xdev -type f -perm /6000 -exec chmod a-s {} +

# The home directory is the tmpfs: ssh reads it from here, not from $HOME.
RUN groupadd --gid 10001 runner \
    && useradd --uid 10001 --gid runner --home-dir /work --no-create-home --shell /bin/bash runner \
    && mkdir /work

COPY runner.py /opt/runner/runner.py

USER 10001:10001
WORKDIR /work
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1

EXPOSE 8060

HEALTHCHECK --interval=30s --timeout=5s --start-period=5s --retries=5 \
    CMD python3 -I -c "import urllib.request; urllib.request.urlopen('http://localhost:8060/health', timeout=3)"

CMD ["python3", "-I", "/opt/runner/runner.py"]
