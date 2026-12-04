#!/bin/sh
# Install Holdview on macOS or Linux:
#
#   curl -LsSf https://ourarash.github.io/holdview/install.sh | sh
#
# Installs uv (https://docs.astral.sh/uv/) if needed, installs Holdview from
# GitHub with Claude support, initializes ~/holdview-workspace, adds a launcher,
# and opens Holdview in your browser. Run it again to update.
set -eu

PACKAGE="${HOLDVIEW_PACKAGE:-holdview[claude] @ git+https://github.com/ourarash/holdview.git}"
WORKSPACE="${HOLDVIEW_WORKSPACE:-$HOME/holdview-workspace}"

say() { printf '%s\n' "$*"; }
fail() { printf 'Holdview could not be installed: %s\n' "$*" >&2; exit 1; }

say ""
say "Installing Holdview, a personal local investment research and decision workspace."
say ""

# 1. uv, which installs Holdview and the Python 3.11+ runtime it runs on.
if ! command -v uv >/dev/null 2>&1; then
    say "Installing uv, which brings its own Python..."
    command -v curl >/dev/null 2>&1 || fail "curl is needed to download uv."
    curl -LsSf https://astral.sh/uv/install.sh | env UV_NO_MODIFY_PATH=1 sh >/dev/null \
        || fail "uv did not install. See https://docs.astral.sh/uv/ for other ways to get it."
    PATH="$HOME/.local/bin:$HOME/.cargo/bin:$PATH"
    export PATH
fi
command -v uv >/dev/null 2>&1 || fail "uv was installed but cannot be found. Open a new terminal and run this again."

# 2. Holdview itself. Running this again updates it.
say "Installing Holdview..."
uv tool install --quiet --upgrade "$PACKAGE" || fail "uv could not install Holdview."
uv tool update-shell >/dev/null 2>&1 || true
BIN_DIR="$(uv tool dir --bin)"
HOLDVIEW="$BIN_DIR/holdview"
[ -x "$HOLDVIEW" ] || fail "Holdview was installed but $HOLDVIEW is missing."

# 3. Initialize private workspace outside any code repository.
"$HOLDVIEW" --data "$WORKSPACE" init >/dev/null

# 4. Add a launcher icon on macOS Desktop or Linux applications menu.
case "$(uname -s)" in
    Darwin)
        if [ -d "$HOME/Desktop" ]; then
            launcher="$HOME/Desktop/Holdview.command"
            cat >"$launcher" <<EOF
#!/bin/sh
# Opens Holdview on your private workspace. Keep this window open while using it.
exec "$HOLDVIEW" serve
EOF
            chmod +x "$launcher"
            say "Added Holdview to your Desktop. Double-click it to open your workspace."
        fi
        ;;
    Linux)
        apps="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
        mkdir -p "$apps"
        cat >"$apps/holdview.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=Holdview
Comment=Personal local investment research and decision workspace
Exec="$HOLDVIEW" serve
Terminal=true
Categories=Office;Finance;
EOF
        say "Added Holdview to your applications menu."
        ;;
esac

say ""
say "Holdview is installed."
say "  Open Holdview:         double-click Holdview, or run: holdview serve"
say "  Try synthetic demo:    holdview --data /tmp/holdview-demo demo && holdview --data /tmp/holdview-demo serve"
say "  Phone access:          holdview serve --remote"
say "  Update Holdview:       run this installer again"
say ""
say "Opening workspace at $WORKSPACE now. Press Ctrl-C to stop."
say ""
[ -n "${HOLDVIEW_NO_LAUNCH:-}" ] && exit 0
exec "$HOLDVIEW" --data "$WORKSPACE" serve
