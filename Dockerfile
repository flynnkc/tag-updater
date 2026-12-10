FROM python:3.11-slim

WORKDIR /app

COPY requirements.txt requirements-code-only.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY src/entrypoint.py ./
COPY src/modules ./modules

ENTRYPOINT ["python", "/app/entrypoint.py"]
