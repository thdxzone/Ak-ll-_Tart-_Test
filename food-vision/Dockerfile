FROM python:3.12-slim
ARG TORCH_INDEX=https://download.pytorch.org/whl/cpu
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 HF_HUB_OFFLINE=1 HF_HUB_DISABLE_TELEMETRY=1 \
    TRANSFORMERS_OFFLINE=1 MODEL_DIR=/models/siglip2 DETECTOR_DIR=/models/owlv2 VLM_DIR=/models/smolvlm FEEDBACK_DB=/data/feedback.sqlite3 DEVICE=auto
WORKDIR /srv
COPY requirements.txt .
COPY app app
COPY labels labels
RUN --mount=type=secret,id=build_ca,target=/run/build-ca.pem \
    if [ -f /run/build-ca.pem ]; then export PIP_CERT=/run/build-ca.pem; fi \
 && pip install --no-cache-dir --index-url "${TORCH_INDEX}" torch==2.8.0 \
 && pip install --no-cache-dir -r requirements.txt \
 && useradd --system --uid 10001 service \
 && mkdir /data && chown service /data
USER 10001
EXPOSE 8090
CMD ["python", "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8090", "--no-access-log", "--log-level", "warning", "--limit-concurrency", "8"]
