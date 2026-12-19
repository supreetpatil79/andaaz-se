#!/bin/bash
# One-time setup for an Ubuntu 24.04 EC2 instance (EC2 user data). The instance role needs bedrock:InvokeModel.
set -euo pipefail
fallocate -l 2G /swapfile && chmod 600 /swapfile && mkswap /swapfile && swapon /swapfile
echo '/swapfile none swap sw 0 0' >> /etc/fstab
apt-get update -y
DEBIAN_FRONTEND=noninteractive apt-get install -y ffmpeg caddy python3.12-venv
useradd -r -m -d /opt/andaaz -s /usr/sbin/nologin andaaz
mkdir -p /opt/andaaz/app /opt/andaaz/web /opt/andaaz/data
chmod 755 /opt/andaaz && chmod 700 /opt/andaaz/data && chown andaaz:andaaz /opt/andaaz/data
