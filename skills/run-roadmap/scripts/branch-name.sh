#!/usr/bin/env bash
# Prints the branch name for an item: bstack/<id>-<slug>, with the slug taken from its ROADMAP.md heading.
# usage: branch-name.sh <item-id> [roadmap=ROADMAP.md]
id=${1:?usage: branch-name.sh <item-id> [roadmap]}; roadmap=${2:-ROADMAP.md}
[ -f "$roadmap" ] || { echo "ERROR: $roadmap not found" >&2; exit 2; }
title=$(awk -v p="### [$id] " 'index($0,p)==1{print substr($0,length(p)+1);exit}' "$roadmap")
[ -n "$title" ] || { echo "ERROR: no heading '### [$id] ...' in $roadmap" >&2; exit 1; }
slug=$(printf '%s' "$title" | tr '[:upper:]' '[:lower:]' | sed -E 's/[^a-z0-9]+/-/g; s/^-+//; s/-+$//' | cut -c1-40 | sed -E 's/-+$//')
if [ -n "$slug" ]; then echo "bstack/$id-$slug"; else echo "bstack/$id"; fi
