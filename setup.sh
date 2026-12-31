#!/bin/sh
set -eu
case "$(uname -s)" in Linux) os=linux;; Darwin) os=darwin;; *) exit 2;; esac
case "$(uname -m)" in x86_64) arch=amd64;; arm64|aarch64) arch=arm64;; *) exit 2;; esac
asset="manta-$os-$arch"
base="https://github.com/AaronChou313/manta/releases/download/v0.3.0"
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
for f in SHA256SUMS "$asset"; do
  curl -fsSL --proto '=https' --proto-redir '=https' "$base/$f" -o "$tmp/$f"
done
(cd "$tmp"; grep "  $asset$" SHA256SUMS | shasum -a 256 -c -)
mkdir -p "$HOME/.local/bin"
install -m 755 "$tmp/$asset" "$HOME/.local/bin/manta.new"
mv -f "$HOME/.local/bin/manta.new" "$HOME/.local/bin/manta"
echo "Installed $HOME/.local/bin/manta"
if [ "$#" -gt 0 ]; then "$HOME/.local/bin/manta" "$@"; fi
