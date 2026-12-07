FROM alpine:3.24
RUN apk add --no-cache python3 py3-pip py3-aiohttp py3-yaml py3-flask py3-requests tzdata \
 && pip install --no-cache-dir --break-system-packages paho-mqtt
COPY run.py modules_host.py extra_links.py extra_links.js profile_data.py index.html /
COPY modules /modules
CMD ["python3", "/run.py"]
