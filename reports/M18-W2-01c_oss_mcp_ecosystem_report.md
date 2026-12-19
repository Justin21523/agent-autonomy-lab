# M18-W2-01c：首波開源 MCP 收編（Serena、codebase-memory-mcp、Playwright／Brave CDP、Context7）

狀態：**verified**（實機），例外列在第 7 節。回滾腳本只做過 **dry-run**。證據：`reports/evidence_w2_01c/`。

## 1. 總表

| 項目 | 版本／授權 | 端點 | 工具數（開放／原有） | 閒置清單／搜尋峰值 token | 記憶體 | 網路 |
| :-- | :-- | :-- | :-- | :-- | :-- | :-- |
| Serena | `serena-agent` 2.1.0／GPL-3.0-or-later（SolidLSP 為 MIT）；`pyright` 1.1.403／MIT | `/mcp/serena`（BM25） | 10／22 | 315／802（原始 schema 約 8,000） | 約 175–203 MiB，`ai-coding.slice`，閒置 180 s 退出 | 無（`--unshare-net`） |
| codebase-memory-mcp | 0.13.0／MIT（`checksums.txt` 相符） | `/mcp/codebase`（BM25） | 13／17 | 304／1,005（原始約 5,800） | `ai-coding.slice`，閒置 300 s 退出 | 無（`--unshare-net`） |
| Playwright MCP（既有） | `@playwright/mcp` 0.0.86／Apache-2.0（≥ 0.0.40，涵蓋 CVE-2025-9611） | `/mcp/web`、`/mcp/web-read` | 不變 | 不變 | 不變 | 沙盒瀏覽器（原有行為） |
| Brave CDP | 系統 Brave（Chrome/155） | `brave-cdp` 指令，`127.0.0.1:9222` | 不適用 | 不適用 | 按需 | 一般瀏覽器 |
| Context7 | `@upstash/context7-mcp` 4.9.15／MIT | `/mcp/docs_online` | 2／2 | 約 1,483 | 閒置 300 s 退出 | **聯網**，僅 `daily_online` |

安裝位置：`/mnt/c/ai_tools/{serena,codebase-memory,context7}`。啟動器：`/mnt/c/ai_tools/mcp-gateway/oss_mcp.py`。閘道差異：`evidence_w2_01c/gateway.diff`。

## 2. 與工單前提不同的實查結果

1. **Serena 有啟動回報**：每次啟動向 `oraios-software.de/serena_usage.php` 送作業系統與版本。已用 `SERENA_USAGE_REPORTING=false` 關閉，外層 `--unshare-net` 另擋一層。
2. Serena dashboard 會抓遠端公告、查 PyPI 版本：已關閉 dashboard 與 GUI log。
3. `--context ide-assistant` 在 2.x 已改名 `ide`。
4. Serena 的 Python LSP 預設用 `uvx` 臨時下載：改成預先鎖版安裝，用 `ls_path` 指定。
5. **Playwright 的 `chromiumSandbox` 現況是 `false`**（`--no-sandbox`），不是工單說的「維持 true」。實測 agent 沙盒內 Chromium 回報 `No usable sandbox`；要開必須放寬外層沙盒的 userns 限制，屬削弱安全控制，**未更動**。隔離邊界仍是 bubblewrap（`agent-run`）。

## 3. 隔離設計

- **檔案**：三個新 server 都在 `bwrap` 內，`/home`、`/mnt`、`/tmp`、`/run/user` 清空，只掛回工具目錄；Serena／codebase 另掛目前專案（codebase 唯讀）。
- **敏感檔**：`.env`、`*.env`、`.env.*`、`server.env`、`*secret*`、`*token*`、`.ssh`、`.gnupg`、`*.pem`、SSH 私鑰在啟動時以空檔蓋住。負向測試用 7 個 canary，codebase 圖譜、`search_code`、索引資料庫與 Serena `search_for_pattern` 都找不到；一般檔的 `visible_symbol` 有被索引。
- **索引位置**：`/mnt/c/ai_tools/codebase-memory/index/`（不在 Drive 同步清單內）。
- **profile 閘門**：閘道要求 `X-MCP-Profile`，不符回 403、不啟動後端。`docs_online` 只收 `daily_online`；`serena`／`codebase` 收 `daily_online`、`coding_offline`。這是**防設定誤用**，不是安全邊界：持有 token 的客戶端可以自填標頭。
- **slice**：`~/.config/systemd/user/ai-coding.slice`（`MemoryHigh=6G`、`MemoryMax=8G`），實測 cgroup 路徑為 `ai.slice/ai-coding.slice`。

### 各 CLI 可用範圍

| CLI | `coding_offline`（Serena、codebase） | `daily_online`（加 Context7） | 本次實跑 |
| :-- | :-- | :-- | :-- |
| `claude-local` | 有 | 有 | `daily_online` 呼叫 codebase 成功 |
| `pi-local` | 有 | 有 | `coding_offline` 呼叫 codebase 成功 |
| `omp-local` | 有 | 有 | `daily_online` 呼叫 Serena 成功；`3d_factory` 下完全沒碰三個端點 |
| `hermes-local` | **無** | **無** | 見下 |
| `opencode`／`opencode2` | 無（沒有 profile 機制） | 無 | 壓縮端點實測成功 |

**Hermes 沒有接**：它的 MCP 連線由常駐的 `ailocal` gateway 持有，環境變數在第一次啟動時固定，`${MCP_PROFILE}` 標頭反映的不是當次 profile。若它以 `daily_online` 啟動，之後的考試呼叫仍會連到 Context7。實測抓到後已把設定與啟動器還原成原檔。

## 4. D8b 併發探針（H3＋`iq3s`＋Blender，各 10 分鐘）

門檻：`iq3s` 短探針中位數 ≥ 47.7 tok/s。三輪全部列出。

| 輪次 | Serena | 暖機 | 短探針中位數（n／最低／最高） | 長文中位數 | H3 中位數（6/6 success） | `ai.slice` 尖峰 | 結果 |
| :-- | :-- | :-- | :-- | :-- | :-- | :-- | :-- |
| 1 `d8b` | 有 | **無** | **43.85**（6／31.9／49.1） | 49.35 | 104.4 s | 37.8 GiB | ❌ |
| 2 `d8b_warm_serena` | 有 | D8b-5 同序 | **48.4**（7／47.0／49.1） | 49.45 | 102.5 s | 35.7 GiB | ✅ |
| 3 `d8b_warm_control` | 無（對照） | D8b-5 同序 | **48.2**（7／44.5／49.1） | 49.85 | 102.5 s | 37.3 GiB | 對照 |

- 第 1 輪漏了 D8b-5 基準本來就有的暖機，不能和基準比；但數字照列。第 1 輪中段也有 38.3、41.3 的低值，只用「沒暖機」解釋不完全。
- 暖機後有無 Serena 差 0.2 tok/s，看不出影響。每組只有一輪、n=7，只代表本次條件。
- 三輪 `oom_kill`、oomd、Xid 都是 0；第 2 輪 Serena 查詢 22/22 成功、LSP 全程載入；結束後自動退出（含 Serena 的兩輪約 170、160 s）。
- H3 中位數比 D8b-5 的 99.56 s 高約 3%–5%。
- Blender 工作停在 `TIER1_QC: FAILED`，D8b-5 基準那次也相同，負載可比；該輸入模型本身過不了 QC，本次未查。

## 5. CLI 實跑

- `opencode`、`opencode2`：`search_tools` → `call_tool(browser_tabs list)` 成功（`opencode_run.txt`、`opencode2_run.txt`、`opencode_gateway_audit.jsonl`），補齊 W2-01b 缺口。
- `omp-local`（`daily_online`）：`omp_gateway_audit.jsonl` 有 `search_tools`、`get_symbols_overview` 成功紀錄；模型最後回覆超過 100 s 被測試時限中斷。
- `claude-local`（`daily_online`）、`pi-local`（`coding_offline`）：`search_tools` → `call_tool(list_projects)` 成功（`claude_pi_gateway_audit.jsonl`、`claude.txt`、`pi.txt`）。前一次三個 CLI 並行時 `claude-local`、`pi-local` 逾時，改依序執行後通過。
- Context7 真實查詢（`fastmcp`）成功（`context7_and_serena.txt`）。

## 6. 回歸

- `test_w2_01a_fastmcp429.py` 14/14、`test_w2_01b_bm25_gateway.py` 12/12、`test_w2_01c_oss_mcp.py` 14/14（`test_w2_01*.txt`）。
- `W2-01c` 前一次完整執行為 13/14（`test_w2_01c_run1_fail.txt`）：閒置測試檢查所有 Serena scope，同時在跑的 `claude-local`／`pi-local` 各持有一個。稽核顯示測試自己的 scope 在 185 s 已回收。測試改為只檢查自己客戶端的 scope，之後在沒有其他 CLI 時重跑通過。
- 回滾 `--dry-run` 通過（`rollback_dryrun.txt`）。
- `local_zero_cloud_smoke.py`：**28/28**、追蹤 4,099 個程序、**0 違規**（`smoke_report.json`）。它走 stdio，不經 `:8770`。
- `D8B_CHECK=ALL_OK`（`d8b_check.txt`）。

## 7. 限制與未達項

1. `chromiumSandbox: true` **未達成**（第 2 節第 5 點）。
2. Hermes 沒有接 Serena／codebase／Context7（第 3 節）；建議併入 `W2-02` 升級時處理。
3. Serena 目前只支援 Python；`.mjs`／TypeScript 需另裝離線 language server。
4. 一次只有一個作用中專案（`code-project <資料夾>` 切換，後端退出後生效）。
5. 敏感檔遮蔽在後端啟動時決定；啟動後才新增的敏感檔，要等閒置退出、下次啟動才會遮。
6. `*token*` 會一併排除 `tokenizer.py` 這類原始碼。
7. 客戶端連線時的 `tools/list` 就會啟動後端（不是第一次工具呼叫才啟動）。
8. 回滾只做過 dry-run；回滾不刪三個工具目錄。
9. `brave-cdp --headless` 對 SIGTERM 不退出，測試時用 SIGKILL 結束。
10. `local_zero_cloud_smoke.py` 會清空 `--out` 所在資料夾；要指到獨立子資料夾。

## 8. 日常指令

```
code-project /mnt/c/ai_projects/<專案>     # 切換 Serena／codebase 的專案
MCP_PROFILE=coding_offline claude-local    # 離線程式碼工具
MCP_PROFILE=daily_online claude-local      # 再加 Context7（聯網）
brave-cdp                                  # 127.0.0.1:9222
```

回滾：`agent-autonomy-lab/scripts/rollback_w2_01c_oss_mcp.sh`（快照 `/mnt/c/ai_tools/mcp_gw_bak_m18_w2_01c/`）。

## 9. H3 對接點

- 未改 H3 程式與資料庫；壓測用 D8a 的 c78 等價 graph 直接送 `:8188`，輸出已由腳本清除。
- H3 之後若要讓 Agent 讀 `minimax-h3-comfyui`，用 `code-project` 指過去即可；Serena 有寫入工具；因 H3 對 Agent 唯讀，啟動器把 `minimax-h3-comfyui` 固定唯讀掛載。
