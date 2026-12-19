# M18-W2-02a 視覺見證清單

| 證據 | 路徑 | 內容 |
| :---- | :---- | :---- |
| 終端錄影 | `reports/visual_acceptance/W2-02a/hermes_v102_3d_smoke.cast` | Hermes **v1.0.7** `MCP_PROFILE=3d_factory hermes-local` 實跑：`search_tools` → `call_tool(search_3d_assets)`、`call_tool(run_deterministic_gates)` |
| Trace 截圖 | `reports/visual_acceptance/W2-02a/trace_ui_8083.png` | 同一會話，1920x1080，Thinking 與 `tool_call` 已展開 |

檔名依工單沿用 `v102`，實際版本是 v1.0.7（Justin 2026-12-20 改定）。

## 重播

```sh
asciinema play /mnt/c/ai_projects/agent-autonomy-lab/reports/visual_acceptance/W2-02a/hermes_v102_3d_smoke.cast
```

## 任務摘要（取自錄影與閘道稽核）

- 模型：`llm-local/iq3s`（本機）；錄影長度 62.4 s，Hermes 回報會話 59 s。  
- LLM 回合 5（`:8083`）；Hermes 回報 12 則訊息（1 則使用者）、10 次工具呼叫（含工具說明讀取等內部呼叫）。  
- 閘道實際紀錄：`search_tools` ×2、`search_3d_assets`、`run_deterministic_gates`（各經 `call_tool` 一次），全部成功。  
- 結果：回傳 3 個燈籠資產；deterministic gates `passed: true`。  
- 祕密掃描：比對 12 個 token/key 值，0 命中；無 `Bearer` 字串。  
- 截圖檢查：console 0 error、無水平捲軸。

錄影不在 `strace` 下；零雲端證據以 `reports/evidence_w2_02a/hermes_smoke/` 為準。