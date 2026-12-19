#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Test build of the Flatpak from the current working tree (not from the git tag in the manifest).
#   bash packaging/flatpak/local-build.sh            build + install for the current user
#   bash packaging/flatpak/local-build.sh --lint     only run flatpak-builder-lint on manifest and build
# Needs: flatpak install flathub org.flatpak.Builder org.kde.Sdk//5.15-25.08 org.kde.Platform//5.15-25.08 \
#                          com.riverbankcomputing.PyQt.BaseApp//5.15-25.08
set -euo pipefail

HERE="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"
ROOT="$(cd "$HERE/../.." && pwd)"
APP=io.github.dajuly20.Etikettor
LOCAL="$HERE/$APP.local.yml"
BUILDER=(flatpak run org.flatpak.Builder)

# Same manifest, but the etikettor module is built from this checkout (type: dir) instead of the release tag.
python3 - "$HERE/$APP.yml" "$LOCAL" "$ROOT" <<'EOF'
import sys, yaml
src, dst, root = sys.argv[1:]
m = yaml.safe_load(open(src, encoding="utf-8"))
mod = next(x for x in m["modules"] if isinstance(x, dict) and x.get("name") == "etikettor")
mod["sources"] = [{"type": "dir", "path": root, "skip": ["packaging/flatpak/build", "packaging/flatpak/repo",
                                                         "packaging/flatpak/.flatpak-builder", ".git"]}] + \
                 [s for s in mod["sources"] if s.get("type") != "git"]
yaml.safe_dump(m, open(dst, "w", encoding="utf-8"), sort_keys=False, allow_unicode=True)
print("wrote", dst)
EOF

cd "$HERE"
if [[ "${1:-}" == "--lint" ]]; then
    flatpak run --command=flatpak-builder-lint org.flatpak.Builder manifest "$APP.yml" || true
    [[ -d repo ]] && flatpak run --command=flatpak-builder-lint org.flatpak.Builder repo repo || true
    exit 0
fi
"${BUILDER[@]}" --user --install --force-clean --repo=repo build "$LOCAL"
echo "Start: flatpak run $APP"
