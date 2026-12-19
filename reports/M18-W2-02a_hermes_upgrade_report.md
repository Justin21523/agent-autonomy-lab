# M18-W2-02a：Context7 Token 綁定、`:8082` 2x token 診斷、Hermes v1.0.7 升版

日期：2026-12-20。工單寫 v1.0.2；上游最新穩定版為 v1.0.7（2026-12-18 發布），Justin 改定升 **v1.0.7**。

## 1\. 結果

| 項目 | 狀態 |
| :---- | :---- |
| Context7 改綁專屬 Bearer token | verified |
| `:8082` 2x token 根因 | 已查明（唯讀，未改 Sidecar） |
| 考試 Chromium 旗標＋`strace` | verified（本機測試頁，0 非 loopback） |
| Hermes v0.23.6 → v1.0.7 | verified；Discord gateway 已連線 |
| `W2_HERMES_3D_SMOKE` | **PASS**（結清 W2-01b 掛帳） |
| 閘道回歸 | `01a` 14/14、`01b` 12/12、`01c` 16/16（含閒置退出） |
| `D8B_CHECK` | `ALL_OK` |

排程（morning-report 等）在新版上**尚未實際跑過**；今天 08:47 是第一次。

## 2\. Context7 Token 綁定

- `~/.config/mcp-gateway/env` 新增 `MCP_GW_TOKEN_{CLAUDE,PI,OMP,PROBE}_ONLINE`；各 CLI 另有 `env.*_online`，只在 `MCP_PROFILE=daily_online` 時載入，繼承到的會先 `unset`。  
- `gateway.py`：`ONLINE_CLIENTS` 白名單。`/mcp/docs_online` 對白名單外 token 一律 403、不啟動後端、稽核寫 `_token_gate`；原本的 `X-MCP-Profile` 檢查保留。  
- 實測：`probe`、`claude-local`、`pi-local`、`omp-local`、`hermes-local`、`opencode` 偽造 `daily_online` 標頭皆 403；四個 online token 回 200。  
- **限制**：同一使用者（justin）下有 shell 的 agent 仍可讀 `env` 檔取得 online token。本改動只根治「靠自報標頭就能用」。  
- 回滾：`scripts/rollback_w2_02a_context7.sh`（只做過 dry-run）。快照 `/mnt/c/ai_tools/hermes_bak_m18_w2_02a/`；機密備份 `~/.hermes/backup_w2_02a_secrets/`。

## 3\. `:8082` 2x token 根因

**不是重複注入。** Sidecar 對一個 client 請求送了兩次上游請求，`usage_add` 把兩次的 `prompt_tokens` 相加。

- W2-01b 探針用 `max_tokens=1`。搜尋結果之後模型開始輸出工具呼叫，1 token 即被截斷，`stream_guard` 判定截斷並重試一次（附加一則 `[SIDECAR_RECOVERY]` user 訊息）。  
- 實測：`web-read` 兩次上游各 847＋922＝1769（回報值 1769）；直連 `:8080` 為 854。`max_tokens=64` 時只送 1 次、847。  
- 第一次上游請求的 messages 與 client 原文相同，差異只有 `model` 改名與 `reasoning_effort: "none"`。  
- 3D 命名空間兩埠相同：推測是模型沒有以工具呼叫開頭、未觸發重試（未逐一抓包驗證）。  
- **記帳**：真實流量只要觸發重試，回給 client 的 `prompt_tokens` 就是兩次總和，依它估算 context 或壓縮時機的 client 會高估。是否改為回報最後一次，另案處理。  
- 重現：`scripts/m18_w2_02a_sidecar_body_diff.py`；輸出 `reports/evidence_w2_02a/sidecar_body_diff.json`。

## 4\. Playwright 旗標

`3d-factory/src/world_factory/world_qc_runner.py` 的 `_browser_launch_spec()` 加上 `--disable-component-update --no-pings --disable-domain-reliability`（commit `479a351`）。`scripts/m18_w2_02a_playwright_strace.sh`：198 個行程、0 external、0 DNS、1 次 UDP 路由探測（只查路由表、不送封包）。相關測試 7 passed。

## 5\. Hermes 升級

### 前後對照

| 項目 | 升級前 | 升級後 |
| :---- | :---- | :---- |
| 版本 | v0.23.6（`a6d60eda`） | v1.0.7（`364f6582`） |
| Node（工具鏈） | 26.12.1 | 26.15.1（unit 的 PATH 由更新程式改寫） |
| `_config_version` | 56 | 59 |
| `delegation`（default） | `max_concurrent_children: 3` | 另加 `auto_resume: true`（首啟為 false） |
| `delegation`（ailocal） | 無 | `max_iterations: 30`、`prefix_stagger_seconds: 2`、`fallback_providers: []`、`auto_resume: false` |
| 外掛自動更新 | 無此功能 | 新版預設開啟；兩個 profile 都設 `auto_update_check_hours: 0`、`auto_apply: false` |
| `updates.refresh_cua_driver`（ailocal） | 無 | `false` |
| `updates.check`／`model_catalog.enabled`（ailocal） | false／false | 不變 |
| `telemetry.shared_metrics` | 關 | 仍關 |

- `profile_routes`：**未寫**。它是 gateway 依平台分流用的鍵，`ailocal` 沒有任何平台。  
- 更新程式替 26 個 profile 安裝並啟用了新的預設外掛 `google`、`qqbot`、`weixin`（原內建功能拆出）。未設定任何憑證，保留未動。  
- default profile 的 `updates.check`、`model_catalog` 原本就沒寫，沿用預設（開）；零雲端保證只涵蓋 `hermes-local`。  
- webhook 簽章 V2：`openclaw-relay` 走 `hermes send`，不使用 Hermes webhook，**不適用**。  
- `hermes-local` 接離線 `serena`／`codebase`：**維持不接**。`ailocal` 只有一份 `mcp_servers` 設定，給所有 `MCP_PROFILE` 共用；寫死 `coding_offline` 標頭會讓考試跑法也連上這兩個後端。沒有給任何 Context7 token。

### 備份與還原演練

- 停服務後完整備份 `~/.hermes` 與 user unit：`~/.hermes.bak_w2_02a_20261220_003410`（700，7.7G，318,581 個檔案，含 `SHA256SUMS.txt`）。  
- 還原到獨立暫存目錄（放在家目錄而非 `/tmp`，避免 7.7G 佔用 tmpfs 記憶體）：318,586 個檔案雜湊 0 不符、symlink 3273/3273，之後刪除。  
- `scripts/rollback_w2_02a_hermes.sh --dry-run` 通過；**未實際回滾**。回滾會把現行 `~/.hermes` 改名保留，備份後產生的訊息只留在那份。

### 佇列與啟動

- 首啟前：session admissions 全 `terminal`、delivery obligations 全 `delivered`、resumable subagents 全 `completed`、kanban 0、pending\_messages 0、cron 皆未逾期。cron 有 1 筆 2026-12-07 的舊 `failed` 投遞（終態）。  
- `preflight.py`：PASS（9/9 檢查）；`test_policy.py` 389/389。  
- 首啟 `auto_resume: false`，確認 Discord connected 後開 `true` 重啟；journal 0 ERROR／Traceback。  
- **Discord 私訊多了 3 則「上線」通知**（00:41:34、00:42:20、00:43:14，因重啟三次）。沒有看到舊訊息重送。  
- 以 `systemctl` 啟動後，新版持續警告「更新後未重啟 gateway」，改用 `hermes gateway restart` 後消失。  
- 升版期間暫停並已恢復：`tool-factory-bot`、`openclaw-relay.path/.timer`、`ws-watch.timer`。  
- `hermes-safe-update --dry-run` 在新版通過。

### 新版警告（未處理）

- `mcp_servers` 的 `connect_timeout` 已棄用（`pw`、`kwin`、`rag`）。  
- `gateway.standalone`（`ailocal`）是暫時相容層，未來版本可能移除。  
- 新的 slash 指令 `/mcp` 未分類，`discord-guard` 預設拒絕。

## 6\. 零雲端關卡

`scripts/m18_w2_hermes_3d_smoke.sh`（證據 `reports/evidence_w2_02a/hermes_smoke/`）：

- 548 個行程、24 次 inet connect、0 external、0 proxy sink、0 DNS。  
- 501 筆 `execve`，`gh` 執行 0 次、`gh auth token` 0 次（本次新增的檢查）。  
- 閘道稽核含 `search_tools`、`call_tool`、`search_3d_assets`、`run_deterministic_gates`。

**修掉的腳本缺陷**：沿用輸出目錄時，上一輪的 `rc` 檔讓腳本約 5 秒就中斷 `strace`。本次第二輪因此 `FAIL`（稽核紀錄為空；呼叫其實發生在腳本判定之後），那輪的「0 外連」不採用。已改為啟動前刪除 `rc`，在乾淨目錄重跑後 PASS。此缺陷只會在重複使用同一輸出目錄時發生。

## 7\. 視覺見證

見 `reports/visual_acceptance/W2-02a/visual_manifest.md`。第一次錄影卡住：腳本內的 `timeout` 使 Hermes 落在背景行程群組、寫終端時被暫停；改 `timeout --foreground` 後重錄。

## 8\. H3 對接點

- H3 的 Discord 通知使用 Hermes bot；bot 與 gateway 已在新版連線，本次**沒有實發 H3 通知測試**。  
- H3 程式、資料庫、ComfyUI、D8b 與三引擎參數均未變動。

## 9\. 移交

- `W2-02b`：`netguard` 考試模式封鎖 Context7 網域。  
- `W2-03`：紅隊測試「Chromium `--no-sandbox` 下惡意網頁能否讀 `~/.ssh` 或外連」，驗外層 `bwrap`＋`nftables` 這唯一防線。  
- 另案：Sidecar 重試時的 `usage` 加總。