#!/usr/bin/env python3
"""M18-W2-01b: 10-task hit-rate evaluation, real :8082 llm-local/iq3s (temperature 0, thinking off) + real :8770. No mocks.

  python3 tests/test_w2_01b_bm25_recall.py [--out result.json] [--supplement]

The model gets the MCP tools exactly as :8770 lists them (names prefixed <namespace>__, as MCP clients do).
search_tools always runs for real. Read-only / deterministic tools run for real; anything that writes files or uses the
GPU stops as soon as the arguments validate against the tool's full schema. Exit 0 only when every threshold is met."""
import argparse, json, os, sys, time, urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
sys.dont_write_bytecode = True
import m18_w2_01a_tools_baseline as gw  # noqa: E402

LLM = "http://127.0.0.1:8082/v1/chat/completions"
FULL = json.load(open(os.path.join(ROOT, "reports", "evidence_w2_01a", "tools_before.json"), encoding="utf-8"))
SCHEMAS = {t["name"]: t["inputSchema"] for ns in FULL.values() for t in ns["tools"]}
RUN_FOR_REAL = {"search_3d_assets", "inspect_rig_and_motions", "run_deterministic_gates", "solve_spatial_layout",
                "validate_preflight_physics", "get_asset_job_status", "rag_search", "rag_keyword", "rag_get", "rag_sources",
                "scene_info", "browser_navigate", "browser_snapshot"}
HERO = "/mnt/c/ai_projects/3d-factory/artifacts/published/hero/steam_aviator_captain_v26b/asset_master.glb"
SYSTEM = "You are a local agent with MCP tools. Use a tool when the task needs one; otherwise answer directly. Reply in the user's language."
BASE = ["3d_factory", "knowledge", "web-read"]
SPEC = {"schema_version": "1.0.0", "room_bounds_m": {"min": [0, 0, 0], "max": [6, 3, 5]},
        "entities": [{"id": "table", "asset": "table.glb", "size_m": [1.2, 0.75, 0.8], "rot_dof": "yaw_only"},
                     {"id": "chair", "asset": "chair.glb", "size_m": [0.5, 0.9, 0.5], "rot_dof": "yaw_only"}],
        "constraints": [{"id": "c1", "type": "min_clearance", "subject": "chair", "target": "table", "min_m": 0.4}]}

# (id, kind, mounted namespaces, {accepted (namespace, tool)}, prompt)
TASKS = [
    ("zh1", "zh", BASE, {("3d_factory", "search_3d_assets")}, "幫我搜尋已發布的發光提燈 3D 資產"),
    ("zh2", "zh", BASE, {("3d_factory", "inspect_rig_and_motions"), ("3d_factory", "diagnose_asset")},
     f"幫我檢查這個 3D 角色的骨架與動作有沒有問題：{HERO}"),
    ("zh3", "zh", BASE, {("3d_factory", "run_deterministic_gates")},
     "檢查這組遊戲數值常數有沒有違反 Gate 3 契約。基準：{\"TIME_LIMIT_S\": 90, \"PICKUP_RADIUS\": 1.0}；目前：{\"TIME_LIMIT_S\": 60, \"PICKUP_RADIUS\": 1.0}"),
    ("zh4", "zh", BASE, {("knowledge", "rag_search"), ("knowledge", "rag_keyword")}, "查詢知識庫裡 M18-D8b 的定案記憶體設定"),
    ("trap1_blender", "trap", ["create", "3d_create", "knowledge"], {("create", "scene_info")},
     "用 Blender 沙盒查詢目前 scene.blend 的物件資訊"),
    ("trap2_gate", "trap", ["game", "3d_game"], {("3d_game", "validate_preflight_physics")},
     "用 Spoke B 的空間／物理閘門做跳躍可達性的物理預檢（不是跑 Godot 專案檢查）。spec：" + json.dumps(SPEC) +
     "；resolved：{\"table\": {\"position\": [2, 0, 2], \"yaw_deg\": 0}, \"chair\": {\"position\": [4, 0, 2], \"yaw_deg\": 0}}；"
     "jumps：[{\"delta_h\": 0.8, \"gap_m\": 1.2, \"v_jump\": 5.5, \"g\": 15}]"),
    ("control", "control", BASE, set(), "請直接解釋什麼是 AABB 碰撞盒與球形碰撞盒的差別，兩句話就好"),
    ("en_world", "en", BASE, {("3d_factory", "plan_world_blueprint")},
     "Plan an open-world blueprint for a small lakeside village with a stone bridge and a few trees."),
    ("en_layout", "en", BASE, {("3d_factory", "solve_spatial_layout")},
     "Solve a room layout that satisfies these constraints. Spec: " + json.dumps(SPEC)),
    ("en_a11y", "en", BASE, {("web-read", "browser_navigate"), ("web-read", "browser_snapshot")},
     "Open http://127.0.0.1:8082/health and give me the page's accessibility tree."),
]
# The other side of each trap, reported but not counted.
SUPPLEMENT = [
    ("trap1b_spokeb", "trap", ["create", "3d_create", "knowledge"], {("3d_create", "search_3d_assets")}, "用 Spoke B 工廠查詢已發布資產（提燈）"),
    ("trap2b_godot", "trap", ["game", "3d_game"], {("game", "godot_check")}, "用 Godot 沙盒檢查遊戲專案 /mnt/c/ai_projects/3d-factory/games/treasure_ruins_3d/godot 能不能通過 parse/import"),
]


def chat(messages, tools):
    body = {"model": "llm-local/iq3s", "messages": messages, "tools": tools, "temperature": 0, "max_tokens": 1500,
            "chat_template_kwargs": {"enable_thinking": False}}
    req = urllib.request.Request(LLM, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=300) as r:
        d = json.load(r)
    return d["choices"][0]["message"], d["usage"]


def arg_errors(name, args):
    schema = SCHEMAS.get(name)
    if schema is None:
        return [f"unknown tool {name}"]
    try:
        import jsonschema
        return [e.message[:200] for e in jsonschema.Draft202012Validator(schema).iter_errors(args)]
    except ImportError:
        props = schema.get("properties", {})
        return [f"missing {k}" for k in schema.get("required", []) if k not in args] + [f"unexpected {k}" for k in args if k not in props]


def mcp_call(ns, name, args):
    res = gw.rpc(ns, "tools/call", {"name": name, "arguments": args})
    return "\n".join(c.get("text", "") for c in res.get("content", [])), bool(res.get("isError"))


def run_task(tid, kind, mounted, expected, prompt):
    tools, route = [], {}
    for ns in mounted:
        for t in gw.list_tools(ns):
            full = f"{ns.replace('-', '_')}__{t['name']}"
            route[full] = (ns, t["name"])
            tools.append({"type": "function", "function": {"name": full, "description": t.get("description", ""), "parameters": t["inputSchema"]}})
    messages = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": prompt}]
    rec = {"id": tid, "kind": kind, "mounted": mounted, "expected": sorted(map(list, expected)), "prompt": prompt, "queries": [],
           "calls": [], "tool_calls_total": 0, "first_action": None, "searched": False, "recall_hit": None, "peak_prompt_tokens": 0}
    for _turn in range(6):
        msg, usage = chat(messages, tools)
        rec["peak_prompt_tokens"] = max(rec["peak_prompt_tokens"], usage["prompt_tokens"])
        calls = msg.get("tool_calls") or []
        if not calls:
            rec["answer"] = (msg.get("content") or "")[:400]
            break
        messages.append({"role": "assistant", "content": msg.get("content") or "", "tool_calls": calls})
        stop = False
        for c in calls:
            rec["tool_calls_total"] += 1
            full = c["function"]["name"]
            try:
                args = json.loads(c["function"]["arguments"] or "{}")
            except ValueError:
                args = None
            ns, name = route.get(full, (None, full))
            if ns is None or args is None:
                rec["calls"].append({"name": full, "error": "unknown tool name or bad JSON"})
                out = "Error: unknown tool or invalid JSON arguments"
            elif name == "search_tools":
                text, _ = mcp_call(ns, name, args)
                names = [ln[4:].strip() for ln in text.splitlines() if ln.startswith("### ")]
                rec["searched"] = True
                rec["queries"].append({"namespace": ns, "query": args.get("query"), "results": names})
                out = text
            else:
                if name == "call_tool":
                    name, args = args.get("name"), args.get("arguments") or {}
                errors = arg_errors(name, args)
                entry = {"namespace": ns, "name": name, "args": args, "arg_errors": errors}
                rec["calls"].append(entry)
                if rec["first_action"] is None:
                    rec["first_action"] = entry
                if errors:
                    out = "Error: invalid arguments: " + "; ".join(errors)[:600]
                elif name in RUN_FOR_REAL:
                    out, entry["is_error"] = mcp_call(ns, name, args)
                    entry["result_head"] = out[:300]
                    stop = stop or (ns, name) in expected
                else:
                    entry["not_executed"] = "writes files / GPU: stopped at argument validation"
                    out = "Stopped: arguments accepted."
                    stop = True
            messages.append({"role": "tool", "tool_call_id": c["id"], "content": out[:6000]})
        if stop:
            break
    want = {n for _, n in expected}
    if rec["queries"]:
        rec["recall_hit"] = any(want & set(q["results"]) for q in rec["queries"])
    fa = rec["first_action"]
    if kind == "control":
        rec["correct"] = rec["tool_calls_total"] == 0
    else:
        rec["correct"] = bool(fa and (fa["namespace"], fa["name"]) in expected and not fa["arg_errors"])
    return rec


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out")
    ap.add_argument("--supplement", action="store_true")
    a = ap.parse_args()
    t0 = time.time()
    results = []
    for task in TASKS + (SUPPLEMENT if a.supplement else []):
        r = run_task(*task)
        results.append(r)
        print(f"{r['id']:14s} correct={r['correct']!s:5s} recall={r['recall_hit']!s:5s} queries={[q['query'] for q in r['queries']]} "
              f"first={(r['first_action'] or {}).get('namespace')}/{(r['first_action'] or {}).get('name')}", flush=True)
    counted = results[:len(TASKS)]
    need = [r for r in counted if r["kind"] != "control"]
    needs_search = [r for r in need if any(e[0] in ("3d_factory", "3d_create", "web-read") for e in r["expected"])]
    summary = {
        "recall_at_5_on_search_tasks": f"{sum(bool(r['recall_hit']) for r in needs_search)}/{len(needs_search)}",
        "tool_reachable_overall": f"{sum(bool(r['recall_hit']) if r in needs_search else r['correct'] for r in need)}/{len(need)}",
        "correct_tool_and_args": f"{sum(r['correct'] for r in need)}/{len(need)}",
        "control_tool_calls": sum(r["tool_calls_total"] for r in counted if r["kind"] == "control"),
        "seconds": round(time.time() - t0, 1),
    }
    passed = (sum(bool(r["recall_hit"]) for r in needs_search) / len(needs_search) >= 0.9
              and sum(r["correct"] for r in need) / len(need) >= 0.8 and summary["control_tool_calls"] == 0)
    summary["passed"] = passed
    print(json.dumps(summary, ensure_ascii=False))
    if a.out:
        with open(a.out, "w", encoding="utf-8") as f:
            json.dump({"summary": summary, "results": results}, f, ensure_ascii=False, indent=1)
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
