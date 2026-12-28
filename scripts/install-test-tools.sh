#!/usr/bin/env bash
# Install the Linux x86-64 tools in a fresh, disposable directory.
set -euo pipefail
mkdir "${1:?usage: install-test-tools.sh NEW_DIRECTORY}"
cd "$1"

download() {
  curl -q -fsSL --proto '=https' --retry 3 --connect-timeout 15 --max-time 120 -o "$1" "$2"
}

download sc.tar.gz https://github.com/tindy2013/subconverter/releases/download/v0.9.0/subconverter_linux64.tar.gz
download mihomo.gz https://github.com/MetaCubeX/mihomo/releases/download/v1.19.36/mihomo-linux-amd64-v1-v1.19.36.gz
sha256sum -c - <<'HASHES'
884a6d1168267eba076fcdd5171215bacf98c17948ab526e4cbbdcad5f7a0217  sc.tar.gz
5777e4707c64d3b49767509e052783345353d676df04652c50ac4795526f2f0d  mihomo.gz
HASHES
tar -xzf sc.tar.gz
gzip -dc mihomo.gz > mihomo
chmod +x mihomo

# These databases roll independently of the binaries. Verify each published
# checksum and only use the two known filenames, even for the checksum check.
base=https://raw.githubusercontent.com/MetaCubeX/meta-rules-dat/release
for db in geoip.metadb GeoLite2-ASN.mmdb; do
  download "$db" "$base/$db"
  download "$db.sha256sum" "$base/$db.sha256sum"
  read -r digest _ < "$db.sha256sum"
  [[ "$digest" =~ ^[a-f0-9]{64}$ ]]
  printf '%s  %s\n' "$digest" "$db" | sha256sum -c -
done
mv GeoLite2-ASN.mmdb asn.mmdb

python3 -m venv venv
venv/bin/python -m pip install --disable-pip-version-check --only-binary=:all: PyYAML==6.0.3
