#!/bin/bash
# Run from a reviewed local checkout, never from a deploy-writable server clone.
set -euo pipefail
cd "$(dirname "$0")"
payload=$({
cat <<'START'
set -euo pipefail
umask 077
cd /opt/handoff/dev
[[ $(stat -c '%U:%a' .) == root:700 && $(stat -c '%U:%a' .env) == root:600 ]]
echo 'f724680a29c9edc1395304a1516db3c8c8a31e8772a6254d0627023f6ded8e3d  compose.dev.yaml' | sha256sum -c -
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
cd "$tmp"
START
for file in dev.py handoff-dev.service handoff-dev.timer; do
    test -s "$file" || exit 1
    printf "base64 -d > %s <<'DATA'\n" "$file"
    base64 < "$file"
    printf '\nDATA\n'
done
cat <<'END'
systemd-analyze verify "$tmp"/handoff-dev.{service,timer}
python3 -I dev.py --check
if systemctl is-active --quiet handoff-dev.service; then
    echo 'Дождитесь завершения текущего обновления.'
    exit 1
fi
install -m 600 dev.py /opt/handoff/dev/dev.py
install -m 644 handoff-dev.{service,timer} /etc/systemd/system/
systemctl daemon-reload
systemctl start handoff-dev.service || {
    journalctl -u handoff-dev.service -n 20 --no-pager
    exit 1
}
systemctl enable --now handoff-dev.timer
systemctl list-timers handoff-dev.timer --no-pager
journalctl -u handoff-dev.service -n 6 --no-pager
curl -fsS --max-time 10 -H 'Host: 152.228.123.107' http://127.0.0.1/dev/api/v1/ping
echo
END
} | base64 | tr -d '\n')
ssh -t -o StrictHostKeyChecking=yes handoff-admin "printf %s '$payload' | base64 -d | sudo bash -s"
