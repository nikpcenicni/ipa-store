# --- stage 1: build zsign from source (https://github.com/zhlynn/zsign) ---
FROM python:3.13-slim AS zsign-build
RUN apt-get update && apt-get install -y --no-install-recommends \
        git ca-certificates g++ make pkg-config libssl-dev libminizip-dev zlib1g-dev \
    && rm -rf /var/lib/apt/lists/*
# Pinned so the patch below applies; bump ZSIGN_COMMIT deliberately and re-run the signing tests.
ARG ZSIGN_COMMIT=9299685bab7ef99827e06e5dfda93af747386590
RUN git init -q /src/zsign && cd /src/zsign \
    && git remote add origin https://github.com/zhlynn/zsign.git \
    && git fetch -q --depth 1 origin "$ZSIGN_COMMIT" && git checkout -q FETCH_HEAD
# The store's zsign patches (see each patch header and zsign/UPSTREAM.md):
# - per-bundle entitlements (ZSIGN_ENTITLEMENTS_DIR), so app extensions keep their own identity
# - the p12 password from ZSIGN_P12_PASSWORD, so it is not on the command line
COPY zsign/per-bundle-entitlements.patch zsign/p12-password-env.patch /src/
RUN cd /src/zsign && git apply /src/per-bundle-entitlements.patch && git apply /src/p12-password-env.patch
# README build command: cd build/linux && make clean && make  (output: bin/zsign)
RUN cd /src/zsign/build/linux && make clean && make \
    && install -m 0755 "$(find /src/zsign -type f -name zsign -perm -u+x | head -n1)" /usr/local/bin/zsign

# --- stage 2: runtime ---
FROM python:3.13-slim
RUN apt-get update && apt-get install -y --no-install-recommends libssl3 libminizip1 zlib1g openssl \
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
