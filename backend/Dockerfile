# --- stage 1: build zsign from source (https://github.com/zhlynn/zsign) ---
FROM python:3.13-slim AS zsign-build
RUN apt-get update && apt-get install -y --no-install-recommends \
        git ca-certificates g++ make pkg-config libssl-dev libminizip-dev zlib1g-dev \
    && rm -rf /var/lib/apt/lists/*
RUN git clone --depth 1 https://github.com/zhlynn/zsign.git /src/zsign
# README build command: cd build/linux && make clean && make  (output: bin/zsign)
RUN cd /src/zsign/build/linux && make clean && make \
    && install -m 0755 "$(find /src/zsign -type f -name zsign -perm -u+x | head -n1)" /usr/local/bin/zsign

# --- stage 2: runtime ---
FROM python:3.13-slim
RUN apt-get update && apt-get install -y --no-install-recommends libssl3 libminizip1 zlib1g \
    && rm -rf /var/lib/apt/lists/*
COPY --from=zsign-build /usr/local/bin/zsign /usr/local/bin/zsign
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app ./app
RUN useradd --system --uid 10001 --home /app ipastore \
    && mkdir -p /data /storage && chown -R ipastore /data /storage
USER ipastore
ARG APP_VERSION=0.0.0+dev
ENV ZSIGN_BIN=/usr/local/bin/zsign \
    APP_VERSION=${APP_VERSION}
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s CMD python -c "import urllib.request as u; u.urlopen('http://127.0.0.1:8000/healthz')"
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips=*"]
