#!/bin/bash
# Install cc-jobs for the current user: ~/.local/opt/cc-jobs (program), ~/.local/bin/cc-jobs (command).
#   ./install.sh              install / update
#   ./install.sh --register   also register the MCP server with Claude Code (user scope)
# Run it on every machine you want jobs on; list the remote ones in ~/.config/cc-jobs/hosts on the
# machine where Claude Code runs.
set -euo pipefail
SRC=$(cd "$(dirname "$0")" && pwd)
DST=$HOME/.local/opt/cc-jobs
command -v systemd-run >/dev/null || { echo "systemd-run not found: cc-jobs needs systemd" >&2; exit 1; }
mkdir -p "$DST" "$HOME/.local/bin" "$HOME/.config/cc-jobs"
install -m 755 "$SRC/cc-jobs" "$DST/cc-jobs"
install -m 644 "$SRC/mcp.py" "$DST/mcp.py"
ln -sf "$DST/cc-jobs" "$HOME/.local/bin/cc-jobs"
[ -f "$HOME/.config/cc-jobs/hosts" ] || printf '# one ssh host per line, e.g.\n# gpu-box  # the machine with the big GPU\n' > "$HOME/.config/cc-jobs/hosts"
# Starts the --restart-on-boot jobs that a reboot cut off. Does nothing when there are none.
UNITS=$HOME/.config/systemd/user
mkdir -p "$UNITS"
cat > "$UNITS/cc-jobs-boot.service" <<'EOF'
[Unit]
Description=cc-jobs: restart the jobs a reboot cut off

[Service]
Type=oneshot
ExecStart=%h/.local/opt/cc-jobs/cc-jobs boot

[Install]
WantedBy=default.target
EOF
systemctl --user enable --quiet cc-jobs-boot.service
if [ "$(loginctl show-user "$USER" -p Linger --value 2>/dev/null)" != yes ]; then
  echo "note: lingering is off, so jobs stop when you log out, and --restart-on-boot jobs wait for your next login. Turn it on with: sudo loginctl enable-linger $USER"
fi
if [ "${1:-}" = --register ]; then
  claude mcp add -s user cc-jobs -- python3 "$DST/mcp.py"
fi
echo "installed: $HOME/.local/bin/cc-jobs ($DST)"
