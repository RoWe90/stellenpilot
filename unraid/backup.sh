#!/usr/bin/env bash
# Offline backup only. Does not stop, modify or start production.
set -euo pipefail
umask 077
dest=${1:?Pass a new backup directory outside appdata}
stack=${2:-/mnt/user/appdata/stellenpilot-source/unraid}
stack=$(realpath -e "$stack")
test -f "$stack/compose.yaml"
test -f "$stack/.env"
test -f "$stack/Caddyfile"
data=$(docker inspect -f '{{range .Mounts}}{{if eq .Destination "/data"}}{{.Source}}{{end}}{{end}}' Stellenpilot)
data=$(realpath -e "$data")
test -f "$data/jobhunt.db"
dest=$(realpath -m "$dest")
[[ "$dest/" != "$data/"* && "$dest/" != "$stack/"* && ! -e "$dest" ]]
all=$(docker ps -a --format '{{.Names}}')
containers=(Stellenpilot Stellenpilot-Gateway)
if grep -qx Stellenpilot-Scheduler <<<"$all"; then containers+=(Stellenpilot-Scheduler); fi
check_stopped() {
  for c in "${containers[@]}"; do
    [[ $(docker inspect -f '{{.State.Running}}' "$c") == false ]] || { echo "$c is running. No live file copy." >&2; exit 1; }
  done
}
check_stopped
mkdir -m 700 "$dest"
mkdir "$dest/stack"
cp -a "$stack"/{.env,compose.yaml,Caddyfile} "$dest/stack/"
printf '%s\n' "$data" > "$dest/data-path"
images=()
for c in "${containers[@]}"; do
  id=$(docker inspect -f '{{.Image}}' "$c")
  images+=("$id")
  printf '%s %s %s\n' "$c" "$id" "$(docker inspect -f '{{.Config.Image}}' "$c")" >> "$dest/images.txt"
done
docker image save -o "$dest/images.tar" "${images[@]}"
tar -C "$data" -cpf "$dest/appdata.tar" .
check_stopped
tar -tf "$dest/appdata.tar" >/dev/null
tar -tf "$dest/images.tar" >/dev/null
(cd "$dest"; sha256sum appdata.tar images.tar images.txt data-path stack/{.env,compose.yaml,Caddyfile} > SHA256SUMS; sha256sum -c SHA256SUMS)
echo "Verified offline archive at $dest. Keep it private."
