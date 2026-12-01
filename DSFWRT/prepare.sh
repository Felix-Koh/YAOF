#!/usr/bin/env bash
set -euo pipefail
recipe=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
source "$recipe/pins.env"
work=${1:?Usage: prepare.sh WORK_DIRECTORY}
mkdir -p "$work"
work=$(cd "$work" && pwd)

checkout() {
  local url=$1 commit=$2 dest=$3
  if [[ ! -d "$dest/.git" ]]; then
    git init -q "$dest"
    git -C "$dest" remote add origin "$url"
  fi
  git -C "$dest" fetch --depth 1 origin "$commit"
  git -C "$dest" checkout --detach FETCH_HEAD
  [[ $(git -C "$dest" rev-parse HEAD) == "$commit" ]]
}

checkout https://github.com/immortalwrt/immortalwrt.git "$IMMORTAL_COMMIT" "$work/source"
checkout https://github.com/daeuniverse/openwrt-packages.git "$DAE_PACKAGES_COMMIT" "$work/dae-packages"
mkdir -p "$work/source/package/dsfwrt"
for package in honk luci-app-honk luci-lib-daeuniverse vmlinux-btf-builtin; do
  cp -a "$work/dae-packages/$package" "$work/source/package/dsfwrt/"
done
checkout https://github.com/daeuniverse/honk.git "$HONK_COMMIT" "$work/source/package/dsfwrt/honk/src"
checkout https://github.com/eamonxg/luci-theme-aurora.git "$AURORA_THEME_COMMIT" "$work/source/package/dsfwrt/luci-theme-aurora"
checkout https://github.com/eamonxg/luci-app-aurora-config.git "$AURORA_CONFIG_COMMIT" "$work/source/package/dsfwrt/luci-app-aurora-config"

cd "$work/source"
cp "$recipe/feeds.conf" feeds.conf
./scripts/feeds update -a
./scripts/feeds install -a
cp "$recipe/config.seed" .config
# Make a readable running kernel configuration available for verification.
cat >> target/linux/x86/64/config-6.12 <<'EOF'
CONFIG_IKCONFIG=y
CONFIG_IKCONFIG_PROC=y
EOF
cp -a "$recipe/files" .
cp "$work/dae-packages/keys/public-key.pem" files/etc/apk/keys/daeuniverse.pem
find files -type f -path '*/uci-defaults/*' -exec chmod 0755 {} +
chmod 0755 files/usr/sbin/dsfwrt-check
# Keep the directory already used on the live router as well as upstream's default.
printf '%s\n' '/etc/honk/' '/etc/honk/data/' > package/dsfwrt/honk/files/dsfwrt.keep
python3 - <<'PY'
from pathlib import Path
p = Path('package/dsfwrt/honk/Makefile')
s = p.read_text()
old = "printf '%s\\n' '/etc/honk/data/' > $(1)/lib/upgrade/keep.d/honk"
new = "$(INSTALL_DATA) $(PKG_DIR)/files/dsfwrt.keep $(1)/lib/upgrade/keep.d/honk"
assert old in s, 'Upstream Honk keep-file recipe changed'
p.write_text(s.replace(old, new))
PY
make defconfig
python3 "$recipe/verify-config.py" .config
./scripts/diffconfig.sh > "$work/effective.seed"
cp .config "$work/build.config"
printf '%s\n' "$work/source"
