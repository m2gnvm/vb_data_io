#!/bin/sh
# Create the basic-auth file from VBDATA_AUTH_USER / VBDATA_AUTH_PASSWORD at
# start-up (no password hash in git). Refuses to start without credentials.
set -eu
if [ -z "${VBDATA_AUTH_USER:-}" ] || [ -z "${VBDATA_AUTH_PASSWORD:-}" ]; then
    echo "VBDATA_AUTH_USER and VBDATA_AUTH_PASSWORD must be set" >&2
    exit 1
fi
printf '%s:%s\n' "$VBDATA_AUTH_USER" "$(openssl passwd -apr1 "$VBDATA_AUTH_PASSWORD")" \
    > /etc/nginx/.htpasswd
chmod 644 /etc/nginx/.htpasswd
