#!/bin/bash
# calmonis 서버(Docker + Caddy)에 easycal 을 함께 올린다: bash cohost.sh [도메인]
# 도메인이 없으면 이 서버 IP 의 sslip.io 주소를 쓴다. calmonis 의 Caddy 에 블록 하나만 추가하고, 실패하면 되돌린다.
set -e
DOMAIN=${1:-$(curl -s https://checkip.amazonaws.com | tr . -).sslip.io}
CADDY=$(docker ps -qf "name=caddy" | head -1)
[ -n "$CADDY" ] || { echo "calmonis 의 caddy 컨테이너를 찾지 못했습니다"; exit 1; }
NET=$(docker inspect "$CADDY" --format '{{range $k, $v := .NetworkSettings.Networks}}{{$k}}{{end}}')
CF=$(docker inspect "$CADDY" --format '{{range .Mounts}}{{if eq .Destination "/etc/caddy/Caddyfile"}}{{.Source}}{{end}}{{end}}')

[ -d ~/easycal ] || git clone -b main https://github.com/10000sun/easycal ~/easycal
cd ~/easycal && git pull -q
docker build -q -t easycal .
docker rm -f easycal 2>/dev/null || true
docker run -d --name easycal --restart unless-stopped --network "$NET" \
  -v easycal-data:/app/data -e PUBLIC_URL="https://$DOMAIN" easycal

if ! grep -q "reverse_proxy easycal:8000" "$CF"; then
  sudo cp "$CF" "$CF.bak"
  printf '\n# easycal (같은 서버에 함께 올림)\n%s {\n\tencode zstd gzip\n\treverse_proxy easycal:8000\n}\n' "$DOMAIN" | sudo tee -a "$CF" >/dev/null
  # 파일이 교체된 적 있으면 컨테이너는 옛 파일을 보고 있다: 그때는 재시작해야 새 파일을 읽는다
  if docker exec "$CADDY" grep -q "reverse_proxy easycal:8000" /etc/caddy/Caddyfile; then OK="docker exec $CADDY caddy reload --config /etc/caddy/Caddyfile"
  else OK="docker restart $CADDY"; fi
  if ! docker run --rm -e CALMONIS_DOMAIN="$(docker exec "$CADDY" printenv CALMONIS_DOMAIN)" -v "$CF:/etc/caddy/Caddyfile:ro" caddy:2 \
       caddy validate --config /etc/caddy/Caddyfile >/dev/null 2>&1 || ! $OK; then
    sudo cp "$CF.bak" "$CF"; echo "Caddy 설정 적용 실패: 원래대로 되돌렸습니다 (calmonis 는 그대로)"; exit 1
  fi
fi
echo "완료: https://$DOMAIN"
