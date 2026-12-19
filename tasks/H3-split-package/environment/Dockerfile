FROM python:3.12-slim
RUN pip install --no-cache-dir pytest && apt-get update && apt-get install -y --no-install-recommends git && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY repo/ /app/
RUN git config --global user.email a@b.c && git config --global user.name eval && git init -q && git add -A && git commit -qm init
