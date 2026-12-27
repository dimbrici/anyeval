FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends git && pip install --no-cache-dir pytest
WORKDIR /app
COPY repo/ /app/
RUN git init -q \
 && git add -A \
 && git -c user.name=eval -c user.email=eval@example.invalid commit -q -m "starting point"
