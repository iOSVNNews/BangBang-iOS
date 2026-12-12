#!/bin/bash
# Xcode build phase: put the Python runtime, the iOS launcher and the game
# server into BangBang.app. Based on Python.xcframework/build/utils.sh from
# BeeWare's Python-Apple-support, without the per-framework codesign call
# (the IPA is signed later by the CI ad-hoc step or by the user's signer).
set -euo pipefail

XCF="Python.xcframework"
APP="$CODESIGNING_FOLDER_PATH"

sed '/\/usr\/bin\/codesign/d; /Signing framework as/d' "$PROJECT_DIR/$XCF/build/utils.sh" > "$DERIVED_FILE_DIR/bb_utils.sh"
# shellcheck disable=SC1091
source "$DERIVED_FILE_DIR/bb_utils.sh"

install_stdlib "$XCF"
PYLIB=$(ls -1 "$APP/python/lib" | grep -E '^python3\.[0-9]+$')
echo "Python stdlib: $PYLIB"

# Drop parts of the standard library the game never uses (saves ~40 MB).
for name in test idlelib tkinter turtledemo ensurepip lib2to3 pydoc_data; do
    rm -rf "$APP/python/lib/$PYLIB/$name"
done
find "$APP/python/lib/$PYLIB/lib-dynload" \( -name '_test*' -o -name 'xx*' -o -name '_tkinter*' -o -name '_ctypes_test*' \) -delete
find "$APP/python/lib/$PYLIB" -name '__pycache__' -type d -prune -exec rm -rf {} +

process_dylibs "$XCF" "python/lib/$PYLIB/lib-dynload"

# iOS launcher (ios_main.py, setup page, CA bundle).
rsync -a --delete "$PROJECT_DIR/bundle/app/" "$APP/app/"

# Original game server + sample save + resource pack manifest.
if [ ! -f "$PROJECT_DIR/build_game/packs.json" ]; then
    echo "error: build_game/ is missing (run the CI 'packs' job first)" >&2
    exit 1
fi
rsync -a --delete --exclude '__pycache__' --exclude '*.so' --exclude '*.pyd' --exclude '*.dll' \
    "$PROJECT_DIR/build_game/" "$APP/game/"
echo "Installed game core: $(cat "$APP/game/VERSION")"
