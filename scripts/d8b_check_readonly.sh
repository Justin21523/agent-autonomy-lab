#!/usr/bin/env bash
# M18-W2-02a: read-only D8b check (function body copied from m18_engine_check_sudo_part.sh, no sudo part).
cg=/sys/fs/cgroup/user.slice/user-$(id -u).slice/user@$(id -u).service; ok=1
  chk() { if [ "$2" = "$3" ]; then echo "  OK   $1 = $3"; else echo "  FAIL $1 = $3 (want $2)"; ok=0; fi; }
  echo "D8b five items + core ports:"
  tr '\0' ' ' < "/proc/$(systemctl --user show -p MainPID --value ai-comfyui)/cmdline" 2>/dev/null | grep -q -- '--cache-none' \
    && echo "  OK   ai-comfyui cmdline has --cache-none" || { echo "  FAIL ai-comfyui lacks --cache-none"; ok=0; }
  chk "ai-comfyui MemoryHigh" 9663676416 "$(systemctl --user show -p MemoryHigh --value ai-comfyui)"
  chk "ai.slice MemoryMax" 57982058496 "$(systemctl --user show -p MemoryMax --value ai.slice)"
  chk "user.slice memory.low" 34359738368 "$(cat /sys/fs/cgroup/user.slice/memory.low 2>/dev/null)"
  chk "user-1000.slice memory.low" 34359738368 "$(cat /sys/fs/cgroup/user.slice/user-1000.slice/memory.low 2>/dev/null)"
  chk "user@1000.service memory.low" 34359738368 "$(cat $cg/memory.low 2>/dev/null)"
  chk "ai.slice memory.low" 34359738368 "$(cat $cg/ai.slice/memory.low 2>/dev/null)"
  chk "ai-llm-iq3s memory.low" 34359738368 "$(cat $cg/ai.slice/ai-llm-iq3s.service/memory.low 2>/dev/null)"
  chk "ai-llm-iq3s CPUWeight" 1000 "$(systemctl --user show -p CPUWeight --value ai-llm-iq3s)"
  chk "mcp-gateway CPUWeight" 50 "$(systemctl --user show -p CPUWeight --value mcp-gateway)"
  chk "active LLM profile" iq3s "$(ai-llm status 2>/dev/null | sed -n 's/^active profile: \([a-z0-9-]*\).*/\1/p' | head -1)"
  for port in 8080 8082 8188 8770; do
    ss -ltn "sport = :$port" 2>/dev/null | grep -q LISTEN && echo "  OK   :$port listening" || { echo "  FAIL :$port not listening"; ok=0; }
  done
  chk "h3-studio" active "$(systemctl is-active h3-studio.service)"
  [ $ok = 1 ] && echo "D8B_CHECK=ALL_OK" || echo "D8B_CHECK=FAILED"
