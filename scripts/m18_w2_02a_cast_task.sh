#!/usr/bin/env bash
# M18-W2-02a visual witness: one real 3D Factory task with hermes-local (local model, read-only tools).
#   asciinema rec --headless -c scripts/m18_w2_02a_cast_task.sh reports/visual_acceptance/W2-02a/hermes_v102_3d_smoke.cast
hermes --version 2>/dev/null | head -1
echo '$ MCP_PROFILE=3d_factory hermes-local chat -t 3d_factory --oneshot -q "<3D Factory task>"'
MCP_PROFILE=3d_factory timeout --foreground 180 "$HOME/.local/bin/hermes-local" chat -t 3d_factory --oneshot -q 'Use the 3d_factory MCP tools only. First call search_tools to find the right tools, then use call_tool to run both:
1) search_3d_assets with query "lantern" and top_k 3
2) run_deterministic_gates with baseline_snapshot {"TIME_LIMIT_S": 90, "PICKUP_RADIUS": 1.0} and current_constants {"TIME_LIMIT_S": 90, "PICKUP_RADIUS": 1.0}
Then report the asset ids found and whether the gates passed.'
