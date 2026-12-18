#!/mnt/c/ai_tools/mcp-gateway/venv/bin/python
"""M18-D8b: drive one Spoke B `submit_asset_job` through the :8770 gateway (/mcp/3d_create) so Blender runs as a
child of mcp-gateway.service (i.e. inside ai.slice after 8b-2). Uses an existing generated_raw.glb (input_path),
so no RTX 5080 generation stage is involved: the DAG goes straight to Blender retopo/bake + Tier-1 QC.
mock_vlm=True keeps Tier-2 off the R9700 so the iq3s decode numbers are not polluted by VLM calls.

The bearer token is read from ~/.config/mcp-gateway/env in-process and never printed.

usage: d8b_blender_job.py <input_glb> <asset_id> <out.json>
"""
import asyncio, json, os, sys, time

# isolated artifacts root (allowed by SpokeBGuardMW): staging/published/rag_store of the stress job never touch the
# real 3d-factory library; deleted after the run.
ARTIFACTS_ROOT = "/mnt/c/ai_projects/agent_work/d8b_blender_artifacts"
from fastmcp import Client
from fastmcp.client.transports import StreamableHttpTransport


def token(name="MCP_GW_TOKEN_PROBE"):
    for line in open(os.path.expanduser("~/.config/mcp-gateway/env")):
        if line.startswith(name + "="):
            return line.split("=", 1)[1].strip().strip('"')
    raise SystemExit(f"{name} not found")


async def main(inp, asset_id, out):
    tr = StreamableHttpTransport("http://127.0.0.1:8770/mcp/3d_create", headers={"Authorization": f"Bearer {token()}"})
    rec = {"input_path": inp, "asset_id": asset_id, "t_submit": time.strftime("%Y-%m-%d %H:%M:%S")}
    t0 = time.time()
    async with Client(tr, timeout=7200) as c:
        r = await c.call_tool("submit_asset_job", {"asset_id": asset_id, "input_path": inp, "category": "prop",
                                                   "mock_vlm": True, "cpu_fallback": True, "auto_run": True,
                                                   "artifacts_root": ARTIFACTS_ROOT}, timeout=7200)
        data = r.structured_content or {}
        if not data and r.content:
            try: data = json.loads(r.content[0].text)
            except Exception: data = {"raw": r.content[0].text[:2000]}
    rec["elapsed_s"] = round(time.time() - t0, 1)
    rec["result"] = {k: data.get(k) for k in ("job_id", "status", "current_stage", "error", "published_dir", "stage_history")
                     if k in data} or data
    json.dump(rec, open(out, "w"), indent=1, ensure_ascii=False, default=str)
    print(json.dumps({"elapsed_s": rec["elapsed_s"], "status": data.get("status"), "job_id": data.get("job_id")}))


if __name__ == "__main__":
    asyncio.run(main(*sys.argv[1:4]))
