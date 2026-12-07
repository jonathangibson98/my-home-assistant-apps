ARG BUILD_FROM=ghcr.io/home-assistant/base:3.24
FROM $BUILD_FROM

# Python + aiohttp straight from Alpine (no compiling on a Pi). paho-mqtt 2.x from pip: the location
# half uses the version-2 callback API and Travel Times asks for the version-1 one. Flask, requests,
# curl_cffi (Waze answers only browser-like TLS) and websocket-client are for Travel Times.
RUN apk add --no-cache python3 py3-aiohttp py3-pip py3-yaml tzdata \
 && pip3 install --no-cache-dir --break-system-packages \
      "paho-mqtt>=2,<3" flask==3.0.3 requests==2.32.3 "curl_cffi>=0.16.3" websocket-client==1.8.0

ARG BUILD_VERSION=
ENV MT_VERSION=$BUILD_VERSION

WORKDIR /data

COPY app /app
COPY run.sh /run.sh
RUN chmod a+x /run.sh

HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
  CMD ["wget", "-q", "-O", "/dev/null", "http://127.0.0.1:8099/health"]

CMD [ "/run.sh" ]
