#!/usr/bin/env bash
# Smoke-test the STAGED macOS app (staging/, not dist/): the bundled
# compiler must render PDF/PNG/SVG/HTML, the bundled LSP must start, and
# the editor must stay up headless. Also logs spctl/xattr for information.
#
# Usage (on a Mac, from the repo root, after the staging step):
#   bash scripts/smoke_macos.sh [staging-dir]   # default: staging
#
# Fails loudly on any functional failure. spctl/xattr output is
# informational only: ad-hoc signatures are not notarized, so Gatekeeper
# rejection is expected and must not fail the build.
set -euo pipefail
cd "$(dirname "$0")/.."

STAGING="${1:-staging}"
APP="$STAGING/easy-math-editor.app"
BIN="$APP/Contents/MacOS"
EDITOR_BIN="$APP/Contents/MacOS/easy-math-editor"

# Print MESSAGE as a GitHub Actions error annotation and exit 1.
fail() { echo "::error::$*" >&2; exit 1; }

[ -d "$APP" ] || fail "expected staged app at $APP (run the staging step first)"
[ -x "$BIN/easy-math-lang" ] || fail "missing helper $BIN/easy-math-lang"
[ -x "$BIN/ezmath" ] || fail "missing helper $BIN/ezmath"
[ -x "$BIN/easy-math-lsp" ] || fail "missing helper $BIN/easy-math-lsp"
[ -x "$EDITOR_BIN" ] || fail "missing editor binary $EDITOR_BIN"

TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

echo "== compiler version =="
"$BIN/easy-math-lang" --version

echo "== PDF: examples/01-beginner/01-hello-math.ezmath =="
"$BIN/easy-math-lang" examples/01-beginner/01-hello-math.ezmath "$TMP/smoke.pdf"
[ -s "$TMP/smoke.pdf" ] || fail "compiler produced an empty PDF"

# PNG/SVG with several pages land as stem-1.ext, stem-2.ext, ... — accept
# either the single file or the paged siblings, but all must be non-empty.
assert_files() {
  local base="$1"
  if [ -s "$base" ]; then return 0; fi
  local stem="${base%.*}" ext="${base##*.}" hits=0 f
  for f in "$stem"-*."$ext"; do
    [ -s "$f" ] || fail "empty paged output $f"
    hits=1
  done
  [ "$hits" = 1 ] || fail "no output produced for $base"
}

echo "== PNG export =="
"$BIN/easy-math-lang" --format png examples/01-beginner/01-hello-math.ezmath -o "$TMP/smoke.png"
assert_files "$TMP/smoke.png"

echo "== SVG export =="
"$BIN/easy-math-lang" --format svg examples/01-beginner/01-hello-math.ezmath -o "$TMP/smoke.svg"
assert_files "$TMP/smoke.svg"

echo "== HTML export =="
"$BIN/easy-math-lang" --format html examples/01-beginner/01-hello-math.ezmath -o "$TMP/smoke.html"
[ -s "$TMP/smoke.html" ] || fail "compiler produced an empty HTML file"

echo "== *draw offline (vendored CeTZ bundle, no network) =="
[ -f "$APP/Contents/Frameworks/typst-packages/preview/cetz/0.4.2/typst.toml" ] \
  || fail "vendored cetz missing from the app bundle (Contents/Frameworks/typst-packages)"
mkdir -p "$TMP/home" "$TMP/cache" "$TMP/data"
cat > "$TMP/draw.ezmath" <<'EOF'
*draw(
    *point(A = 0, 0)
    *point(B = 3, 4)
    *line(A ; B)
)
EOF
# A dead proxy turns any download attempt into a loud failure; the
# redirected cache dirs must stay empty because the bundle serves CeTZ.
HOME="$TMP/home" XDG_CACHE_HOME="$TMP/cache" XDG_DATA_HOME="$TMP/data" \
  http_proxy=http://127.0.0.1:9 https_proxy=http://127.0.0.1:9 \
  HTTP_PROXY=http://127.0.0.1:9 HTTPS_PROXY=http://127.0.0.1:9 \
  "$BIN/easy-math-lang" "$TMP/draw.ezmath" "$TMP/draw.pdf" \
  || fail "frozen compiler failed to compile *draw without network"
[ -s "$TMP/draw.pdf" ] || fail "compiler produced an empty *draw PDF"
if find "$TMP/home" "$TMP/cache" "$TMP/data" -name 'typst' -type d -print -quit | grep .; then
  fail "typst downloaded packages despite the vendored bundle"
fi

echo "== LSP starts and stays up =="
sleep 10 | "$BIN/easy-math-lsp" >"$TMP/lsp.log" 2>&1 &
LSP_PID=$!
sleep 2
if kill -0 "$LSP_PID" 2>/dev/null; then
  echo "easy-math-lsp alive after 2s (pid $LSP_PID)"
  kill "$LSP_PID" 2>/dev/null || true
  wait "$LSP_PID" 2>/dev/null || true
else
  set +e
  wait "$LSP_PID"
  code=$?
  set -e
  fail "easy-math-lsp exited early with code $code (log: $(cat "$TMP/lsp.log"))"
fi

echo "== Qt platform plugins (cocoa must be bundled) =="
PLATFORMS="$APP/Contents/Frameworks/PySide6/Qt/plugins/platforms"
ls -l "$PLATFORMS" || fail "missing Qt platforms plugin dir $PLATFORMS"
[ -f "$PLATFORMS/libqcocoa.dylib" ] || fail "missing libqcocoa.dylib — Qt platform plugin not bundled"

echo "== editor launches headless =="
if command -v timeout >/dev/null 2>&1; then
  # GNU timeout: 124 means "still running when killed" -> success.
  set +e
  QT_QPA_PLATFORM=offscreen timeout 8 "$EDITOR_BIN" >"$TMP/editor.log" 2>&1
  code=$?
  set -e
  [ "$code" = 124 ] \
    || fail "editor exited early with code $code (log tail: $(tail -20 "$TMP/editor.log"))"
  echo "editor still running at 8s (exit 124) — OK"
else
  QT_QPA_PLATFORM=offscreen "$EDITOR_BIN" >"$TMP/editor.log" 2>&1 &
  ED_PID=$!
  sleep 8
  if kill -0 "$ED_PID" 2>/dev/null; then
    echo "editor still running at 8s (pid $ED_PID) — OK"
    kill "$ED_PID" 2>/dev/null || true
    wait "$ED_PID" 2>/dev/null || true
  else
    set +e
    wait "$ED_PID"
    code=$?
    set -e
    fail "editor exited early with code $code (log tail: $(tail -20 "$TMP/editor.log"))"
  fi
fi

echo "== spctl/xattr (informational; ad-hoc is not notarized) =="
spctl --assess --type execute -vv "$APP" 2>&1 \
  || echo "(info) spctl rejected — expected without notarization"
xattr -lr "$APP" 2>&1 | head -20 || echo "(info) no xattr output"

echo "SMOKE OK"
