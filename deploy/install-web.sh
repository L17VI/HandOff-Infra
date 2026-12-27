#!/bin/bash
# Run from a reviewed checkout on the Mac after the first successful frontend publish.
set -euo pipefail
cd "$(dirname "$0")"
payload=$({
cat <<'START'
set -euo pipefail
umask 077
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
cd "$tmp"
START
for file in dev.py handoff-web-dev.service handoff-web-dev.timer nginx-dev.conf ../compose.frontend.dev.yaml; do
    test -s "$file" || exit 1
    printf "base64 -d > %s <<'DATA'\n" "${file##*/}"
    base64 < "$file"
    printf '\nDATA\n'
done
cat <<'END'
site=/etc/nginx/conf.d/handoff-dev.conf
dir=/opt/handoff/web-dev
if ! cmp -s nginx-dev.conf "$site"; then
    echo "829dadda0a3fbad3c8e0bd251fb58e5f9dd96a78073a42b1013f7149a0ef5192  $site" | sha256sum -c -
fi
systemd-analyze verify "$tmp"/handoff-web-dev.{service,timer}
HANDOFF_SERVICE=frontend python3 -I dev.py --check
nginx -t
install -d -m 700 "$dir"
exec 9>"$dir/.start.lock"
flock -n 9
install -m 600 dev.py "$dir/dev.py"
install -m 600 compose.frontend.dev.yaml "$dir/compose.dev.yaml"
install -m 644 handoff-web-dev.{service,timer} /etc/systemd/system/
systemctl daemon-reload
flock -u 9
systemctl start handoff-web-dev.service || {
    journalctl -u handoff-web-dev.service -n 15 --no-pager
    exit 1
}
test -s "$dir/.deployed"
curl -fsS --max-time 8 http://127.0.0.1:8082/dev/ | grep '/dev/assets/' >/dev/null
cp -p "$site" original
install -m 644 nginx-dev.conf "$site"
check_routes() {
    curl -fsS --max-time 8 -H 'Host: 152.228.123.107' http://127.0.0.1/dev/ | grep '/dev/assets/' >/dev/null &&
    curl -fsS --max-time 8 -H 'Host: 152.228.123.107' http://127.0.0.1/dev/api/v1/ping | grep '"UP"'
}
if nginx -t && systemctl reload nginx && sleep 1 && check_routes; then
    systemctl enable --now handoff-web-dev.timer
    systemctl list-timers handoff-web-dev.timer --no-pager
else
    cp -p original "$site"
    nginx -t && systemctl reload nginx
    exit 1
fi
END
} | base64 | tr -d '\n')
ssh -t -o StrictHostKeyChecking=yes handoff-admin "printf %s '$payload' | base64 -d | sudo bash -s"
