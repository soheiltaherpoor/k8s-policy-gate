#!/usr/bin/env bash
# Install pinned conftest, kubeconform and kube-linter (Linux x86_64) into a directory on PATH.
#   scripts/install-tools.sh [DIRECTORY]      default: ~/.local/bin
# On macOS use Homebrew (brew install conftest kubeconform kube-linter); the versions below are
# what CI runs, so a different version may behave differently.
set -euo pipefail

CONFTEST_VERSION="0.71.1"
KUBECONFORM_VERSION="0.8.0"
KUBE_LINTER_VERSION="0.8.3"
# kube-linter publishes no checksum file, so the digest of its archive is pinned here.
KUBE_LINTER_SHA256="1a6d8419b11971372971fdbc22682b684ebfb7cf1c39591662d1b6ca736c41df"

dest="${1:-$HOME/.local/bin}"
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
mkdir -p "$dest"

fetch() {
  curl -fsSL --retry 3 -o "$2" "$1"
}

# verify_listed FILE CHECKSUM_FILE: the checksum file lists "<sha256>  <file name>" lines.
verify_listed() {
  local name expected
  name="$(basename "$1")"
  expected="$(awk -v n="$name" '$2 == n || $2 == "*" n { print $1 }' "$2")"
  if [ -z "$expected" ]; then
    echo "error: no checksum for $name in $(basename "$2")" >&2
    exit 1
  fi
  echo "$expected  $1" | sha256sum -c -
}

install_binary() {
  # install_binary DIRECTORY NAME... : copy the first file called one of NAME out of DIRECTORY.
  local dir="$1" found="" name
  shift
  for name in "$@"; do
    found="$(find "$dir" -type f -name "$name" | head -n 1)"
    [ -n "$found" ] && break
  done
  if [ -z "$found" ]; then
    echo "error: none of $* found in the downloaded archive" >&2
    exit 1
  fi
  install -m 0755 "$found" "$dest/$1"
}

echo "conftest $CONFTEST_VERSION"
base="https://github.com/open-policy-agent/conftest/releases/download/v${CONFTEST_VERSION}"
asset="conftest_${CONFTEST_VERSION}_Linux_x86_64.tar.gz"
fetch "$base/$asset" "$tmp/$asset"
fetch "$base/checksums.txt" "$tmp/conftest-checksums.txt"
verify_listed "$tmp/$asset" "$tmp/conftest-checksums.txt"
mkdir "$tmp/conftest" && tar -xzf "$tmp/$asset" -C "$tmp/conftest"
install_binary "$tmp/conftest" conftest

echo "kubeconform $KUBECONFORM_VERSION"
base="https://github.com/yannh/kubeconform/releases/download/v${KUBECONFORM_VERSION}"
asset="kubeconform-linux-amd64.tar.gz"
fetch "$base/$asset" "$tmp/$asset"
fetch "$base/CHECKSUMS" "$tmp/kubeconform-checksums.txt"
verify_listed "$tmp/$asset" "$tmp/kubeconform-checksums.txt"
mkdir "$tmp/kubeconform" && tar -xzf "$tmp/$asset" -C "$tmp/kubeconform"
install_binary "$tmp/kubeconform" kubeconform

echo "kube-linter $KUBE_LINTER_VERSION"
asset="kube-linter-linux.tar.gz"
fetch "https://github.com/stackrox/kube-linter/releases/download/v${KUBE_LINTER_VERSION}/$asset" "$tmp/$asset"
echo "$KUBE_LINTER_SHA256  $tmp/$asset" | sha256sum -c -
mkdir "$tmp/kube-linter" && tar -xzf "$tmp/$asset" -C "$tmp/kube-linter"
install_binary "$tmp/kube-linter" kube-linter kube-linter-linux

if [ -n "${GITHUB_PATH:-}" ]; then
  echo "$dest" >> "$GITHUB_PATH"
fi
export PATH="$dest:$PATH"
conftest --version
kubeconform -v
kube-linter version
echo "installed into $dest"
