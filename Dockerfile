# Docker CLI is only needed by the AitM/Evilginx scenario (`docker exec`).
FROM docker:cli AS dockercli

FROM python:3.12-slim-bookworm

RUN apt-get update && apt-get install -y --no-install-recommends \
    curl ca-certificates \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Install dependencies in a separate layer so source edits don't rebuild it.
COPY pyproject.toml README.md LICENSE ./
COPY phishloom ./phishloom
RUN pip install --no-cache-dir .

COPY . .
COPY --from=dockercli /usr/local/bin/docker /usr/local/bin/docker

RUN mkdir -p /app/data/qr /app/data/assets

EXPOSE 8443

CMD ["uvicorn", "phishloom.main:app", "--host", "0.0.0.0", "--port", "8443", "--proxy-headers"]
