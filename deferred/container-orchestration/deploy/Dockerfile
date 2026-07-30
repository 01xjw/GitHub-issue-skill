# ARCHIVED test/deployment image for the radeon-issue workflow.
# Not built or tested by the active local-only product.

FROM python:3.12-slim

ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update \
 && apt-get install -y --no-install-recommends git curl ca-certificates gnupg \
 && install -m 0755 -d /etc/apt/keyrings \
 && curl -fsSL https://cli.github.com/packages/githubcli-archive-keyring.gpg \
      -o /etc/apt/keyrings/githubcli.gpg \
 && chmod 0644 /etc/apt/keyrings/githubcli.gpg \
 && echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/githubcli.gpg] https://cli.github.com/packages stable main" \
      > /etc/apt/sources.list.d/github-cli.list \
 && apt-get update \
 && apt-get install -y --no-install-recommends gh \
 && rm -rf /var/lib/apt/lists/*

COPY . /src/github-agent-skill
RUN cd /src/github-agent-skill \
 && HOME=/opt/radeon ./install.sh \
 && HOME=/opt/radeon /opt/radeon/.local/bin/radeon-issue --help > /dev/null

ENV PATH="/opt/radeon/.local/bin:${PATH}" \
    RADEON_ISSUE_CONFIG_HOME=/work/config \
    GH_CONFIG_DIR=/work/gh \
    HOME=/work/home \
    PYTHONUNBUFFERED=1

WORKDIR /work
CMD ["radeon-issue", "--help"]
