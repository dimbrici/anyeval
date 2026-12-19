FROM node:24-bookworm-slim@sha256:f3690d9da7fcdea20facb2f14f08cbd0f6e442164d8b4bae44f11e850597b48f

# Versions are pinned: pi, the Command Code provider, pi-meter, bm and herdr.
ARG PI_VERSION=1.8.0
ARG COMMANDCODE_PROVIDER_VERSION=0.8.8
ARG PI_METER_TAG=v0.4.0
ARG BM_TAG=v0.3.0
ARG BM_TGZ_SHA256=c65eea8442115915c07e77d2df69be1864b632eef252a1039cdd83a25ea4df02
ARG HERDR_VERSION=v0.9.1
ARG HERDR_SHA256=f4ccf4de745f2cb9a39a983e9ba3703dad50ec2a58dea83026ceab721bbd8d9e

# bm's helpers need python3 + PyYAML and git; herdr and the relay scripts need bash and curl.
RUN apt-get update \
 && apt-get install -y --no-install-recommends git curl ca-certificates python3 python3-yaml procps \
 && rm -rf /var/lib/apt/lists/*

RUN npm install -g --ignore-scripts @earendil-works/pi-coding-agent@${PI_VERSION} && pi --version

# Harbor's pi adapter runs `. ~/.nvm/nvm.sh; pi ...`; give it a no-op file.
RUN mkdir -p /root/.nvm && printf '# stub: node is on PATH\n' > /root/.nvm/nvm.sh

# herdr: the terminal multiplexer bm starts workers in (linux/arm64 build; Colima on Apple silicon).
RUN curl -fsSL -o /usr/local/bin/herdr \
      https://github.com/herdrdev/herdr/releases/download/${HERDR_VERSION}/herdr-linux-aarch64 \
 && echo "${HERDR_SHA256}  /usr/local/bin/herdr" | sha256sum -c - \
 && chmod +x /usr/local/bin/herdr && herdr --version

# pi-meter, from its tag (the name "pi-meter" on npm is someone else's package). A global npm
# install of a git dependency leaves dangling links, so clone it. Every pi session, workers
# included, discovers the extension in pi's global extensions folder.
RUN git clone -q --depth 1 --branch ${PI_METER_TAG} https://github.com/dimbrici/pi-meter /opt/pi-meter \
 && ln -s /opt/pi-meter/bin/pi-meter.mjs /usr/local/bin/pi-meter \
 && mkdir -p /root/.pi/agent/extensions \
 && ln -s /opt/pi-meter/extensions/meter.ts /root/.pi/agent/extensions/meter.ts \
 && pi-meter --help | head -3

# The Command Code provider, as a pi package.
RUN pi install npm:pi-commandcode-provider@${COMMANDCODE_PROVIDER_VERSION}

# bm: the CLI from the release tarball, then its pi extensions from the same tag.
RUN curl -fsSL -o /tmp/bm.tgz https://github.com/dimbrici/black-museum/releases/download/${BM_TAG}/bm.tgz \
 && echo "${BM_TGZ_SHA256}  /tmp/bm.tgz" | sha256sum -c - \
 && npm install -g /tmp/bm.tgz && rm /tmp/bm.tgz && bm --version
RUN git clone -q --depth 1 --branch ${BM_TAG} https://github.com/dimbrici/black-museum /tmp/bm-src \
 && cp -r /tmp/bm-src/pi-extensions/. /root/.pi/agent/extensions/ \
 && rm -rf /tmp/bm-src

# The repository the orchestrator manages: bm's framework installed with bm's own `bm init`,
# every role routed to Command Code, and the data the worker investigates.
COPY models.yaml /tmp/models.yaml
COPY inventory.csv /app/data/inventory.csv
RUN git config --global user.email eval@example.invalid && git config --global user.name eval \
 && cd /app && git init -q -b main && bm init \
 && cp /tmp/models.yaml .planning/orch/roles/models.yaml \
 && git add -A && git commit -qm "seed" && git status --short

# The commandcode provider talks to the credential proxy sidecar; the key is never in the image.
ENV COMMANDCODE_API_BASE=http://llmproxy:8080/v1

WORKDIR /app
