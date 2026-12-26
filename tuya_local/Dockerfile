# Stay on 3.24 until mitmproxy starts on a newer Alpine (on 3.25 it crashes: no module _zstd)
FROM alpine:3.24
RUN apk add --no-cache python3 py3-pip py3-aiohttp py3-cryptography py3-requests py3-flask py3-pillow py3-yaml tzdata mitmproxy \
 && pip install --no-cache-dir --break-system-packages paho-mqtt tinytuya tuya-device-sharing-sdk segno bleak \
 && mitmdump --version && python3 -c 'import bleak'
COPY run.py day_facts.py ha_ai.py tuya_model.py tuya_cloud.py ci_capture.py ci_plugs.py alcs.py ble_lights.py index.html /
COPY party_lights /party_lights
COPY sleep_tracker /sleep_tracker
COPY calendar_plus /calendar_plus
CMD ["python3", "/run.py"]
