FROM python:3.12-slim

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .
# Ledger is stored here: attach a Railway volume at /app/data so the balance survives restarts
ENV DATA_DIR=/app/data
CMD ["python", "main.py"]
