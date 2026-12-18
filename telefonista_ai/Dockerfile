FROM ubuntu:24.04

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

RUN apt-get update \
 && apt-get install -y --no-install-recommends asterisk curl ca-certificates python3 python3-venv \
 && rm -rf /var/lib/apt/lists/* \
 && rm -rf /etc/asterisk/*

COPY requirements.txt /tmp/requirements.txt
RUN python3 -m venv /opt/venv \
 && /opt/venv/bin/pip install --no-cache-dir -r /tmp/requirements.txt

COPY app /app
WORKDIR /app
CMD ["/opt/venv/bin/python", "/app/main.py"]
