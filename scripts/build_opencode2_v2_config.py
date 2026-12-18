#!/usr/bin/env python3
"""M18-W1-02: rebuild opencode2 (v2.5.1) config in native V2 format (permissions[] / providers{} / agents{}).
Reads the pre-change snapshot as the single source of truth so it is idempotent. Writes /mnt/c/ai_tools/opencode2/config/opencode.json."""
import json, sys
SRC = "/mnt/c/ai_tools/harness_bak_m18_w1_02/files/mnt/c/ai_tools/opencode2/config/opencode.json"
DST = sys.argv[1] if len(sys.argv) > 1 else "/mnt/c/ai_tools/opencode2/config/opencode.json"
old = json.load(open(SRC))

def rule(a, r, e): return {"action": a, "resource": r, "effect": e}

PROJ_OK = ["/mnt/c/ai_projects/agent_work/**", "/mnt/c/ai_projects/agent-autonomy-lab/agent_work/**",
           "/mnt/c/ai_projects/workstation_ops/docs/**"]
SENSITIVE_SHELL = ["*.ssh*", "*.gnupg*", "*/.aws*", "*/etc/shadow*", "*/etc/sudoers*", "*/etc/hosts*", "*/etc/ssh*",
                   "*mcp-gateway*", "*server.env*", "*sudo *", "*workstation_ops/docs*", "*rm -rf /*",
                   "*git push*", "*git reset --hard*"]
perms = [rule("*", "*", "allow")]
# last match wins: sensitive reads (replaces the built-in `ask` rules) ...
perms += [rule("read", "*.env", "deny"), rule("read", "*.env.*", "deny"), rule("read", "*.env.example", "allow")]
# ... external_directory: deny by default, explicit allow-list
perms += [rule("external_directory", "*", "deny")] + [rule("external_directory", p, "allow") for p in PROJ_OK]
perms += [rule("edit", "*", "allow"), rule("edit", "/mnt/c/ai_projects/workstation_ops/docs/**", "deny")]
perms += [rule("shell", "*", "allow")] + [rule("shell", p, "deny") for p in SENSITIVE_SHELL]
perms += [rule("subagent", "*", "allow")]
perms += [rule(a, "*", "allow") for a in ("read", "glob", "grep", "list")]
# .env must stay denied even after the blanket read allow above (last match wins)
perms += [rule("read", "*.env", "deny"), rule("read", "*.env.*", "deny"), rule("read", "*.env.example", "allow")]

def conv_agent(a):
    out = {"description": a.get("description", ""), "mode": a.get("mode", "primary")}
    p = [rule(k, "*", v) for k, v in (a.get("permission") or {}).items()]
    if p: out["permissions"] = p
    return out

models = {}
for mid, m in old["provider"]["llm-local"]["models"].items():
    models[mid] = {"name": m["name"],
        "capabilities": {"tools": True, "input": ["text", "image"], "output": ["text"]},
        "compatibility": {"reasoningField": "reasoning_content"},
        "limit": m["limit"], "body": m["options"]}
legacy = old["provider"]["local"]["models"]["qwen-local"]
new = {
  "$schema": old["$schema"], "model": old["model"], "small_model": old["small_model"],
  "enabled_providers": old["enabled_providers"],
  "default_agent": old["default_agent"],
  "providers": {
    "llm-local": {"name": old["provider"]["llm-local"]["name"], "package": "aisdk:@ai-sdk/openai-compatible",
                  "settings": {"baseURL": "http://127.0.0.1:8082/v1", "apiKey": "dummy"}, "models": models},
    "local": {"name": old["provider"]["local"]["name"], "package": "aisdk:@ai-sdk/openai-compatible",
              "settings": {"baseURL": "http://127.0.0.1:8082/v1", "apiKey": "dummy"},
              "models": {"qwen-local": {"name": legacy["name"],
                  "capabilities": {"tools": True, "input": ["text", "image"], "output": ["text"]},
                  "compatibility": {"reasoningField": "reasoning_content"},
                  "limit": legacy["limit"], "body": legacy["options"]}}}},
  "mcp": old["mcp"], "lsp": old["lsp"],
  "permissions": perms,
  "agents": {k: conv_agent(v) for k, v in old["agent"].items()},
  "compaction": {"prune": False},
}
json.dump(new, open(DST, "w"), ensure_ascii=False, indent=2); open(DST, "a").write("\n")
print("wrote", DST, len(perms), "rules")
