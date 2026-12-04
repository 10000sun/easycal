#!/bin/bash
# Lightsail(Ubuntu 22.04/24.04)에서 한 번 실행: sudo bash setup.sh 도메인
# 도메인이 없으면 고정 IP 로 만든 sslip.io 주소를 쓴다(예: 3-35-1-2.sslip.io). https 인증서는 Caddy 가 자동 발급
set -e
DOMAIN=${1:-$(curl -s https://checkip.amazonaws.com | tr . -).sslip.io}
apt-get update -y && apt-get install -y python3-venv git caddy
[ -d /opt/easycal ] || git clone -b main https://github.com/10000sun/easycal /opt/easycal
cd /opt/easycal && git pull
python3 -m venv .venv && .venv/bin/pip install -q -r requirements.txt
cat > /etc/systemd/system/easycal.service <<UNIT
[Unit]
After=network.target
[Service]
WorkingDirectory=/opt/easycal
Environment=PUBLIC_URL=https://$DOMAIN
ExecStart=/opt/easycal/.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000 --proxy-headers
Restart=always
[Install]
WantedBy=multi-user.target
UNIT
printf '%s {\n  reverse_proxy 127.0.0.1:8000\n}\n' "$DOMAIN" > /etc/caddy/Caddyfile
systemctl daemon-reload && systemctl enable --now easycal && systemctl restart easycal caddy
echo "완료: https://$DOMAIN"
