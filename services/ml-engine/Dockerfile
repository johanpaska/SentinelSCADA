FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    MODBUS_SPEC_PATH=/app/shared/modbus_spec.json \
    MODEL_DIR=/app/models \
    DATA_DIR=/app/data

WORKDIR /app

COPY services/ml-engine/requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt

COPY shared/ /app/shared/
COPY services/virtual-plc/register_map.py /app/plc_shared/register_map.py
COPY services/virtual-plc/physics_sim.py /app/plc_shared/physics_sim.py
COPY services/ml-engine/ /app/

RUN mkdir -p /app/models /app/data && \
    useradd --create-home --shell /bin/bash appuser && \
    chown -R appuser:appuser /app
USER appuser

EXPOSE 8002

CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8002"]
