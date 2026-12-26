FROM python:3.12-slim
RUN pip install --no-cache-dir pytest \
 && apt-get update && apt-get install -y --no-install-recommends git tzdata \
 && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY repo/ /app/
RUN git init -q && git add -A && git -c user.email=eval@example.com -c user.name=eval commit -qm init
