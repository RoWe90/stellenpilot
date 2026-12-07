#!/usr/bin/env bash
# Standalone RC stack, no production writes or service interruptions.
set -euo pipefail
umask 077
cd "$(dirname "$0")/.."
snapshot=$(realpath -e "${1:?Pass the directory of a consistent, extracted snapshot}")
dest=/mnt/user/appdata/stellenpilot-staging
image=stellenpilot:1.0.0-rw.1-rc.1
[[ ! -e "$dest" && ! -L "$dest" ]] || { echo "Staging path already exists. Preserve it before retrying." >&2; exit 1; }
test -f "$snapshot/jobhunt.db"
test -f unraid/.env.staging
if grep -qE "HIER_DEN_BCRYPT_HASH_EINTRAGEN|REPLACE_ME" unraid/.env.staging; then
  echo "Set an independent staging gateway password first." >&2
  exit 1
fi
compose=(docker compose -p stellenpilot-staging --env-file unraid/.env.staging -f unraid/compose.staging.yaml)
"${compose[@]}" config --quiet
"${compose[@]}" build stellenpilot
test "$(docker run --rm --entrypoint python "$image" -c 'import stellenpilot; print(stellenpilot.__version__)')" = "1.0.0+rw.1"
docker run --rm --network none -v "$PWD/scripts:/checks:ro" --entrypoint python "$image" /checks/synthetic_smoke.py
# Mount only a fresh parent directory. Neither the app nor the converter can write to the source.
parent=$(mktemp -d /mnt/user/appdata/.stellenpilot-prepare.XXXXXXXX)
docker run --rm --network none --user 0:0 --entrypoint python \
  -v "$snapshot:/snapshot:ro" -v "$parent:/prepared" -v "$PWD/scripts:/checks:ro" \
  "$image" /checks/stage_snapshot.py /snapshot /prepared/data
test -f "$parent/data/.staging-verified"
owner=$("${compose[@]}" config --format json | docker run --rm -i --network none --entrypoint python "$image" -c 'import json,sys; print(json.load(sys.stdin)["services"]["stellenpilot"]["user"])')
[[ "$owner" =~ ^[0-9]+:[0-9]+$ ]]
chown -R "$owner" "$parent/data"
mv -Tn "$parent/data" "$dest"
rmdir "$parent"
"${compose[@]}" up -d --wait --no-build
docker exec Stellenpilot-Staging stellenpilot --home /data doctor
"${compose[@]}" ps
