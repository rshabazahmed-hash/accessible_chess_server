FROM python:3.12-slim

WORKDIR /app
COPY requirements-server.txt ./requirements-server.txt
RUN pip install --no-cache-dir -r requirements-server.txt
COPY online_server.py ./online_server.py

ENV PYTHONUNBUFFERED=1
CMD ["sh", "-c", "uvicorn online_server:app --host 0.0.0.0 --port ${PORT:-8000}"]
