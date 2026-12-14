#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
destination=${1:?Pass an SSH destination.}
[[ $destination =~ ^([a-zA-Z_][a-zA-Z0-9_.-]*@)?[a-zA-Z0-9]([a-zA-Z0-9.-]*[a-zA-Z0-9])?$ ]] || {
    echo 'Invalid SSH destination.' >&2; exit 2;
}

# Receive the entire bundle before changing the installation. The timer is paused
# only during installation; an in-progress refresh is allowed to finish normally.
IFS= read -r -d '' remote <<'REMOTE' || true
set -eu
stage=$(mktemp -d)
paused=0
installing=0
files='clock_face.py pi_health.py astronomy.py sun_moon.py status.py'
units='epaper-clock.service epaper-clock.timer'
cleanup() {
    result=$?
    trap - EXIT HUP INT TERM
    if [ "$installing" = 1 ]; then
        echo 'Deployment failed; restoring the previous files.' >&2
        for file in $files; do
            if [ -f "$stage/old/$file" ]; then
                cp -p "$stage/old/$file" "$HOME/epaper/$file" || result=1
            else
                rm -f "$HOME/epaper/$file" || result=1
            fi
        done
        for file in $units; do
            if [ -f "$stage/old/$file" ]; then
                sudo -n install -m 0644 "$stage/old/$file" "/etc/systemd/system/$file" || result=1
            else
                sudo -n rm -f "/etc/systemd/system/$file" || result=1
            fi
        done
        sudo -n systemctl daemon-reload || true
    fi
    if [ "$paused" = 1 ]; then sudo -n systemctl start epaper-clock.timer || result=1; fi
    rm -rf "$stage"
    exit "$result"
}
trap cleanup EXIT
trap 'exit 1' HUP INT TERM
tar -xzf - -C "$stage"
for file in $files $units; do test -f "$stage/$file"; done
python3 - "$stage" <<'PY'
import pathlib, sys
for name in ('clock_face.py', 'pi_health.py', 'astronomy.py', 'sun_moon.py', 'status.py'):
    path = pathlib.Path(sys.argv[1], name)
    compile(path.read_bytes(), str(path), 'exec')
PY
account=$(id -un)
case "$account" in ''|*[!A-Za-z0-9_-]*) echo 'Unsupported remote account name.' >&2; exit 1;; esac
case "$HOME" in /*) ;; *) echo 'Remote HOME must be absolute.' >&2; exit 1;; esac
case "$HOME" in *[!A-Za-z0-9_./-]*) echo 'Unsupported remote home path.' >&2; exit 1;; esac
sed -e "s|^User=.*|User=$account|" \
    -e "s|/home/pi/epaper|$HOME/epaper|g" \
    "$stage/epaper-clock.service" > "$stage/service"
mv "$stage/service" "$stage/epaper-clock.service"
mkdir -p "$HOME/epaper" "$stage/old"
for file in $files; do
    if [ -f "$HOME/epaper/$file" ]; then cp -p "$HOME/epaper/$file" "$stage/old/$file"; fi
done
changed=0
for file in $units; do
    if [ -f "/etc/systemd/system/$file" ]; then cp -p "/etc/systemd/system/$file" "$stage/old/$file"; fi
    if ! cmp -s "$stage/$file" "/etc/systemd/system/$file"; then changed=1; fi
done
sudo -n systemctl stop epaper-clock.timer
paused=1
while :; do
    state=$(systemctl show -p ActiveState --value epaper-clock.service)
    case "$state" in active|activating|deactivating|reloading) sleep 1;; *) break;; esac
done
installing=1
for file in $files; do install -m 644 "$stage/$file" "$HOME/epaper/$file"; done
if [ "$changed" = 1 ]; then
    for file in $units; do sudo -n install -m 644 "$stage/$file" "/etc/systemd/system/$file"; done
    sudo -n systemctl daemon-reload
fi
sudo -n systemctl enable epaper-clock.timer
sudo -n systemctl start epaper-clock.timer
paused=0
installing=0
echo 'Deployed. The timer will refresh the display at its next scheduled tick.'
REMOTE
tar --format=ustar -czf - clock_face.py pi_health.py astronomy.py sun_moon.py status.py epaper-clock.service epaper-clock.timer |
    ssh -- "$destination" "$remote"
