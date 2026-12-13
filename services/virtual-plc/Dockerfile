FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    MODBUS_SPEC_PATH=/app/shared/modbus_spec.json

WORKDIR /app

COPY services/virtual-plc/requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt

COPY shared/ /app/shared/
COPY services/virtual-plc/ /app/

RUN useradd --create-home --shell /bin/bash appuser && chown -R appuser:appuser /app
USER appuser

EXPOSE 5020 8001

CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8001"]
