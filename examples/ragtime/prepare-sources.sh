#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"
mkdir -p sources
fetch(){
  local name="$1" repo="$2" rev="$3" tmp
  [[ ! -e "sources/$name" ]] || { echo "sources/$name already exists; remove manually to refresh"; return; }
  tmp=$(mktemp -d)
  git -C "$tmp" init -q
  git -C "$tmp" fetch -q --depth 1 "$repo" "$rev"
  mkdir "sources/$name"
  git -C "$tmp" archive FETCH_HEAD | tar -x -C "sources/$name"
  rm -rf "$tmp"
}
fetch ragtime https://github.com/baitisj/ragtime.git f34c02acbed3905acba1cd6cac705624097211ad
fetch arcade https://github.com/tcarwash/radio_arcade.git 6f7b89e2e856402f3efc6af491be13aed35e063a
fetch pixelqso https://github.com/tcarwash/pixelqso.git 713d36421de426aee1a454104082da2f8ee6c95a
fetch data2g https://github.com/arodland/Data2G.git 65ef62d0a867e941dd29dc617685343c8bb61ace
