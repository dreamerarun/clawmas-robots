#!/usr/bin/env bash
# Clawmas robot room: the Christmas living room in Isaac Sim 5.1 with a local control API for OpenClaw.
#   ./run_sim.sh               GUI on the desktop (:0) + director API on 127.0.0.1:8790
#   ./run_sim.sh --headless    no window, API only (clips and stills still render)
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"
export DISPLAY="${DISPLAY:-:0}"
if [ -z "${XAUTHORITY:-}" ] && [ -f "/run/user/$(id -u)/gdm/Xauthority" ]; then
  export XAUTHORITY="/run/user/$(id -u)/gdm/Xauthority"
fi
# PYTHONPATH may carry ROS 2 / a custom OpenUSD build; Isaac must not see them.
exec env -u PYTHONPATH "${ISAACSIM_ROOT:-$HOME/isaacsim}/python.sh" scripts/clawmas_scene.py "$@"
