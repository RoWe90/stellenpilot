#!/usr/bin/env bash
# Exercise the image under its non-root user, then check Caddy against a disposable app.
set -euo pipefail
image=${1:?Pass a local image tag}
version=$(python -c 'import tomllib; print(tomllib.load(open("pyproject.toml","rb"))["project"]["version"])')
test "$(docker run --rm --entrypoint python "$image" -c 'import stellenpilot; print(stellenpilot.__version__)')" = "$version"
docker run --rm --network none --entrypoint python -v "$PWD/scripts:/checks:ro" "$image" /checks/synthetic_smoke.py
network="stellenpilot-check-$$"
app="sp-app-$$"
gateway="sp-gateway-$$"
cleanup() {
  docker rm -fv "$app" "$gateway" >/dev/null 2>&1 || true
  docker network rm "$network" >/dev/null 2>&1 || true
}
trap cleanup EXIT
docker network create "$network" >/dev/null
docker run -d --network "$network" --network-alias stellenpilot --name "$app" "$image" serve --no-browser
password=$(openssl rand -hex 24)
hash=$(docker run --rm caddy:2.10-alpine caddy hash-password --plaintext "$password")
docker run -d --network "$network" --name "$gateway" -p 127.0.0.1::8443 \
  -e STELLENPILOT_HOST=localhost -e CADDY_PASSWORD_HASH="$hash" \
  -v "$PWD/unraid/Caddyfile:/etc/caddy/Caddyfile:ro" caddy:2.10-alpine
url="https://localhost:$(docker port "$gateway" 8443/tcp | cut -d: -f2)"
# Only the disposable localhost CA is untrusted in CI.
request() { curl --noproxy '*' -4ksS --max-time 5 -o /dev/null -w '%{http_code}' "$@"; }
for i in {1..30}; do
  if [[ $(request -u "stellenpilot:$password" "$url/healthz" || true) == 200 ]]; then break; fi
  sleep 1
done
[[ $(request "$url/api/state") == 401 ]]
[[ $(request -u "stellenpilot:$password" "$url/api/state") == 200 ]]
[[ $(request -u "stellenpilot:$password" -H 'Origin: https://evil.example' -H 'X-Jobhunt: 1' -d '{}' "$url/api/settings") == 403 ]]
[[ $(request -u "stellenpilot:$password" -H "Origin: $url" -H 'X-Jobhunt: 1' -d '{}' "$url/api/settings") == 200 ]]
