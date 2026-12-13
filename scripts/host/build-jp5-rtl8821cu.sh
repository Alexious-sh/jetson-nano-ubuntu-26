#!/usr/bin/env bash
# Optional post-step after scripts/host/build-jp5-kernel.sh: build and install
# the out-of-tree Realtek RTL8811CU / RTL8821CU / RTL8731AU USB Wi-Fi driver
# (8821cu.ko, from Rhizomatica/rtl8821cu) into an existing WORK_DIR/out before
# packing with pack-jp5-kernel.sh or passing --kernel WORK_DIR/out to
# nano26-convert.
#
#   bash scripts/host/build-jp5-rtl8821cu.sh [WORK_DIR]
#   bash scripts/host/build-jp5-rtl8821cu.sh --undo [WORK_DIR]
#
# What it does:
#   Fetches https://github.com/Rhizomatica/rtl8821cu at pinned commit
#   8b248e9076d54ff9949b77b9edf7b33415bd0591 into WORK_DIR/src/rtl8821cu and
#   cross-compiles 8821cu.ko against WORK_DIR/kbuild (built by
#   build-jp5-kernel.sh).
# What it changes:
#   Installs stripped/signed lib/modules/5.10.216-tegra/extra/8821cu.ko under
#   WORK_DIR/out/modules, updates the modules.* indexes via depmod, records
#   rtl8821cu=<url> <commit> in WORK_DIR/out/build-info.txt, and refreshes
#   WORK_DIR/out/SHA256SUMS.
# How to undo:
#   Run with --undo to remove extra/8821cu.ko (and extra/ if empty), re-run
#   depmod, drop rtl8821cu= from WORK_DIR/out/build-info.txt, and refresh
#   WORK_DIR/out/SHA256SUMS.
#
# Runs as the ordinary user; touches nothing outside WORK_DIR.
set -euo pipefail

undo=0
work_arg=
usage() {
    printf 'Usage (not as root): %s [--undo] [WORK_DIR]\n' "$0"
}
while [[ $# -gt 0 ]]; do
    case $1 in
        --undo)
            undo=1
            shift ;;
        --help)
            usage
            exit 0 ;;
        -*)
            printf 'Unknown option: %s\n' "$1" >&2
            usage >&2
            exit 2 ;;
        *)
            [[ -z $work_arg ]] || { usage >&2; exit 2; }
            work_arg=$1
            shift ;;
    esac
done
if [[ $EUID == 0 ]]; then
    usage >&2
    exit 2
fi

repo=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)
work=$(realpath -m -- "${work_arg:-$repo/artifacts/jp5}")
wifi_url=https://github.com/Rhizomatica/rtl8821cu
wifi_commit=8b248e9076d54ff9949b77b9edf7b33415bd0591   # Realtek RTL8811CU/RTL8821CU v5.12.0
release=5.10.216-tegra
cross=aarch64-linux-gnu-
cc=${cross}gcc-13
hostcc=$(command -v gcc-13 || echo gcc)

export LC_ALL=C KBUILD_BUILD_USER=nano26 KBUILD_BUILD_HOST=build TZ=UTC

need_tools=(depmod sha256sum)
if [[ $undo == 0 ]]; then
    need_tools+=(git make gcc "$cc" "${cross}ld" modinfo)
fi
missing=()
for tool in "${need_tools[@]}"; do
    command -v "$tool" >/dev/null || missing+=("$tool")
done
if [[ ${#missing[@]} -gt 0 ]]; then
    printf 'Missing tools: %s\n' "${missing[*]}" >&2
    exit 3
fi

src=$work/src/linux-tegra-5.10
wifi=$work/src/rtl8821cu
kbuild=$work/kbuild
out=$work/out
logs=$work/logs

for req in "$out/Image" "$out/System.map-$release" "$out/build-info.txt" \
        "$out/modules/lib/modules/$release/modules.dep"; do
    if [[ ! -f $req ]]; then
        printf 'Missing %s: run scripts/host/build-jp5-kernel.sh %s first.\n' "$req" "$work_arg" >&2
        exit 3
    fi
done
if [[ $undo == 0 ]]; then
    if [[ ! -f $src/Makefile || ! -f $kbuild/include/config/kernel.release \
            || $(cat "$kbuild/include/config/kernel.release") != "$release" ]]; then
        printf 'Missing or mismatched kernel build in %s (%s): run scripts/host/build-jp5-kernel.sh first.\n' \
            "$work" "$release" >&2
        exit 3
    fi
fi

refresh_checksums() {
    (cd "$out" && find . -type f ! -name SHA256SUMS -printf '%P\n' | sort | xargs -d '\n' sha256sum > SHA256SUMS)
}

if [[ $undo == 1 ]]; then
    rm -f "$out/modules/lib/modules/$release/extra/8821cu.ko"
    rmdir --ignore-fail-on-non-empty "$out/modules/lib/modules/$release/extra" 2>/dev/null || true
    depmod -ae -F "$out/System.map-$release" -b "$out/modules" "$release"
    tmp_info=$(mktemp "$out/.build-info.XXXXXX")
    grep -v '^rtl8821cu=' "$out/build-info.txt" > "$tmp_info"
    mv "$tmp_info" "$out/build-info.txt"
    refresh_checksums
    printf 'JP5_RTL8821CU_BUILD=UNDONE out=%s\n' "$out"
    exit 0
fi

fetch() { # URL COMMIT DIR
    local url=$1 commit=$2 dir=$3
    printf 'Fetching %s at %s\n' "$url" "$commit"
    if [[ ! -d $dir/.git ]]; then
        git init -q "$dir"
        git -C "$dir" remote add origin "$url"
    fi
    git -C "$dir" fetch --progress --depth 1 origin "$commit"
    git -C "$dir" checkout -q --force --detach FETCH_HEAD
    git -C "$dir" reset -q --hard
    git -C "$dir" clean -q -fdx
    [[ $(git -C "$dir" rev-parse HEAD) == "$commit" ]]
}

mkdir -p "$work/src" "$logs"
printf '== Fetching rtl8821cu source\n'
fetch "$wifi_url" "$wifi_commit" "$wifi"

make_k() {
    make -C "$src" ARCH=arm64 CROSS_COMPILE="$cross" CC="$cc" HOSTCC="$hostcc" O="$kbuild" \
        KCFLAGS=-Wno-error "$@"
}

printf '== Building 8821cu.ko (log in %s/rtl8821cu.log)\n' "$logs"
make_k -j"$(nproc)" M="$wifi" CONFIG_RTL8821CU=m \
    KCFLAGS="-Wno-error -fmacro-prefix-map=$wifi/=rtl8821cu/" \
    modules > "$logs/rtl8821cu.log" 2>&1

printf '== Installing 8821cu.ko\n'
make_k -s INSTALL_MOD_PATH="$out/modules" INSTALL_MOD_STRIP=1 M="$wifi" CONFIG_RTL8821CU=m \
    modules_install > "$logs/rtl8821cu-install.log" 2>&1
rm -f "$out/modules/lib/modules/$release/build" "$out/modules/lib/modules/$release/source"

printf '== Checking outputs\n'
ko=$(find "$out/modules/lib/modules/$release" -name 8821cu.ko)
[[ -n $ko ]]
vermagic=$(modinfo -F vermagic "$ko")
[[ $vermagic == "$release SMP preempt mod_unload modversions aarch64" ]]
grep -q '^extra/8821cu.ko:' "$out/modules/lib/modules/$release/modules.dep"

for path in "$repo" "$work"; do
    if leaks=$(grep -rlaF -- "$path" "$out/modules"); then
        printf 'These name the build directory %s:\n%s\n' "$path" "$leaks" >&2
        exit 4
    fi
done

tmp_info=$(mktemp "$out/.build-info.XXXXXX")
awk -v line="rtl8821cu=$wifi_url $wifi_commit" '
    /^rtl8821cu=/ { next }
    /^device_tree=/ { print; print line; inserted = 1; next }
    /^patches:/ && !inserted { print line; inserted = 1 }
    { print }
    END { if (!inserted) print line }
' "$out/build-info.txt" > "$tmp_info"
mv "$tmp_info" "$out/build-info.txt"

refresh_checksums
sha256sum "$ko"
printf 'JP5_RTL8821CU_BUILD=PASS out=%s\n' "$out"
