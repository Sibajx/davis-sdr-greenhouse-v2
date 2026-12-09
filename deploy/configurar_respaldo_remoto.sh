#!/usr/bin/env bash
# Configura la copia de respaldos FUERA de la Pi (Cloudflare R2, cifrada en la Pi con rclone crypt).
#
#   bash deploy/configurar_respaldo_remoto.sh
#
# Antes (una sola vez, en el panel de Cloudflare): ver docs/GUIA_COMPLETA.md, sección 14.1
#   1. bucket R2 con regla de retención (bucket lock) y regla de ciclo de vida;
#   2. token de API de R2 "Object Read & Write" limitado a ese bucket.
#
# El script:
#   - pide el ID de cuenta, el bucket y el token (la clave secreta no se muestra al escribirla);
#   - genera las dos contraseñas de cifrado y te las muestra UNA vez (guárdalas: sin ellas
#     los respaldos remotos no se pueden abrir);
#   - escribe ~/.config/rclone/rclone.conf (permisos 600) con los remotos davis-r2 y davis-cifrado;
#   - prueba el acceso, activa "respaldo_remoto" en config.json y hace la primera subida.
# No sobrescribe remotos que ya existan.
set -euo pipefail
umask 077
cd "$(dirname "$0")/.."

command -v rclone >/dev/null || { echo "Falta rclone. Instálalo con: sudo apt install rclone"; exit 1; }
CONF="$(rclone config file | tail -1)"
if [ -f "$CONF" ] && grep -q -E '^\[davis-(r2|cifrado)\]' "$CONF"; then
  echo "Ya existen los remotos davis-r2 / davis-cifrado en $CONF. No se tocan."; exit 1
fi

read -rp "ID de la cuenta de Cloudflare (32 caracteres hex): " CUENTA
[[ "$CUENTA" =~ ^[0-9a-f]{32}$ ]] || { echo "ID de cuenta inválido"; exit 1; }
read -rp "Nombre del bucket [davis-respaldos]: " BUCKET; BUCKET=${BUCKET:-davis-respaldos}
[[ "$BUCKET" =~ ^[a-z0-9][a-z0-9-]{1,61}[a-z0-9]$ ]] || { echo "Nombre de bucket inválido"; exit 1; }
read -rp "Access Key ID del token de R2: " KEY_ID
read -rsp "Secret Access Key del token de R2 (no se muestra): " SECRETO; echo
[ -n "$KEY_ID" ] && [ -n "$SECRETO" ] || { echo "Faltan las credenciales"; exit 1; }

P1="$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')"
P2="$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')"
O1="$(printf '%s' "$P1" | rclone obscure -)"
O2="$(printf '%s' "$P2" | rclone obscure -)"

mkdir -p "$(dirname "$CONF")"
cat >> "$CONF" <<EOF

[davis-r2]
type = s3
provider = Cloudflare
access_key_id = $KEY_ID
secret_access_key = $SECRETO
endpoint = https://$CUENTA.r2.cloudflarestorage.com
acl = private
no_check_bucket = true

[davis-cifrado]
type = crypt
remote = davis-r2:$BUCKET
filename_encryption = standard
directory_name_encryption = false
password = $O1
password2 = $O2
EOF
chmod 600 "$CONF"
unset SECRETO

echo "Probando el acceso al bucket..."
if ! rclone lsf "davis-r2:$BUCKET" --max-depth 1 >/dev/null; then
  echo "No se pudo listar el bucket. Revisa el token (Object Read & Write sobre $BUCKET) y vuelve a correr"
  echo "el script después de borrar las secciones [davis-r2] y [davis-cifrado] de $CONF."
  exit 1
fi

python3 - <<'PY'
import json, os, shutil
p = "config.json"
d = json.load(open(p, encoding="utf-8")) if os.path.isfile(p) else {}
if os.path.isfile(p):
    shutil.copy2(p, p + ".antes_remoto")
d["respaldo_remoto"] = "davis-cifrado:"
json.dump(d, open(p, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
print('config.json: "respaldo_remoto": "davis-cifrado:"')
PY

cat <<EOF

================================================================================
 GUARDA ESTAS DOS CONTRASEÑAS EN TU GESTOR DE CONTRASEÑAS (se muestran solo ahora).
 Sin ellas, los respaldos remotos NO se pueden descifrar si la Pi se pierde.
   password  (crypt): $P1
   password2 (crypt): $P2
   bucket: $BUCKET · cuenta: $CUENTA · remoto: davis-r2 (s3) + davis-cifrado (crypt,
   filename_encryption=standard, directory_name_encryption=false)
================================================================================
EOF
unset P1 P2
read -rp "Escribe 'guardadas' cuando las hayas guardado: " OK
[ "$OK" = "guardadas" ] || echo "Aviso: no confirmaste. Si las pierdes, borra el remoto y vuelve a configurarlo."
clear 2>/dev/null || true

echo "Primera subida (puede tardar unos minutos)..."
python3 -m davis_monitor.respaldo --subir && python3 -m davis_monitor.respaldo --listar | tail -3
