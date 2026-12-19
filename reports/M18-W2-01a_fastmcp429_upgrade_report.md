# M18-W2-01a：`:8770` FastMCP 4.2.7 → 4.2.9 升版與 Host/Origin 421 防護

日期：2026-12-19。狀態：**verified**（實機）。回滾腳本只做過 **dry-run**。

## 1\. 結果

| 項目 | 結果 |
| :---- | :---- |
| FastMCP | 4.2.7 → **4.2.9**（`fastmcp-slim` 同版）；新裝 `fastmcp-tasks` 4.2.9 |
| `certifi` | 2026.11.20（原本就 \>= 2026.10.19，未動）；`mcp` 2.3.0、`starlette` 1.10.0、`uvicorn` 0.56.0 不變 |
| 工具清單 | 9 個命名空間 93 個工具，Before / After 原始 JSON 完全相同；Spoke B 17+6+5 \= 28 |
| 421 防護與回歸 | `tests/test_w2_01a_fastmcp429.py` 14/14 PASS |
| 零雲端冒煙 | 28/28 OK、違規 0（範圍限制見第 5 節） |
| 系統紅線 | `:8770` 僅 `127.0.0.1`；`ai.slice`、`OOMScoreAdjust=300`、`CPUWeight=50`；`D8B_CHECK=ALL_OK` |

`BM25SearchTransform` 未掛載；Hermes、OpenClaw、`:8082`、三引擎與 D8b 設定未動。

## 2\. Before / After 工具數與 Schema 基準（W2-01b 壓縮對照用）

`json_chars`＝整份工具定義的緊湊 JSON 字元數；`schema_chars`＝僅 `inputSchema`；`est_tokens`＝`json_chars / 4`（**估算**，本機 `:8080` 沒有 `/tokenize`，未用真實 tokenizer）。Before 與 After 數字相同，只列一次。

| 命名空間 | 工具數 Before / After | json\_chars | schema\_chars | est\_tokens |
| :---- | :---- | ----: | ----: | ----: |
| `knowledge` | 4 / 4 | 1,989 | 930 | 497 |
| `web` | 25 / 25 | 22,669 | 14,967 | 5,667 |
| `web-read` | 8 / 8 | 7,228 | 4,508 | 1,807 |
| `create` | 10 / 10 | 6,264 | 2,196 | 1,566 |
| `game` | 4 / 4 | 2,559 | 937 | 640 |
| `desktop` | 14 / 14 | 7,742 | 5,115 | 1,936 |
| `3d_create` | 17 / 17 | 11,161 | 6,270 | 2,790 |
| `3d_game` | 6 / 6 | 4,157 | 2,503 | 1,039 |
| `3d_world` | 5 / 5 | 1,932 | 1,066 | 483 |

完整工具名稱與原始 schema：`evidence_w2_01a/tools_before.json`、`tools_after.json`。 `/mcp/real` 未列入基準：它需要啟用票證，本工單未啟用；`probe` 身分升版後存取回 403。

## 3\. API 異動清單

| 項目 | 處置 |
| :---- | :---- |
| `http_app(path="/mcp/<ns>", stateless_http=True)`＋合併 routes | **相容，未改**。工單寫 `path="/"`；改用 `Mount` 會改變網址行為（尾斜線轉址），沒有必要 |
| `fastmcp.utilities.lifespan.combine_lifespans` | 原本就正確；沒有使用 `streamable_http_app()` |
| `FastMCPProxy(client_factory=…)` | **相容，未改**。四類中介層（稽核、allow 過濾、Spoke B guard、認證）實測仍生效 |
| 憑證注入／`Authorization` 轉發 | 不適用：後端全是 stdio 子程序，不轉發 HTTP 標頭 |
| 背景任務 `TasksExtension()` | gateway 沒有 `task=True`，**未註冊**；`fastmcp-tasks` 只安裝（連帶 `pydocket`、`redis` 等相依套件） |
| 新增 `HostOriginASGI` | 放在 `AuthASGI` 外層 |
| `requirements.lock.txt` | 依升版後 freeze 更新 |

差異檔：`evidence_w2_01a/gateway.diff`。

### 為什麼自己寫 421 中介層

4.2.9 原始碼查證：`http_app()` 預設 `host_origin_protection=False`（與 DR-M18-3 落差表一致）。內建的 `HostOriginGuardMiddleware` 開啟後，偽造 `Origin` 回 **403**（工單要 421），比對時忽略埠號，且預設放行任何 loopback Origin，因此不採用。

規則：`Host` 必須恰好一個且為 `127.0.0.1:8770` 或 `localhost:8770`；`Origin` 可省略（非瀏覽器客戶端），有帶就必須是 `http://` 加上述兩者；其餘一律 421，且在認證之前。

## 4\. 421 與回歸測試輸出

`evidence_w2_01a/test_w2_01a.txt`：

```
test_bad_token_401 ... ok
test_no_token_401 ... ok
test_real_desktop_still_gated ... ok
test_421_comes_before_auth ... ok
test_forged_host_421 ... ok
test_forged_origin_421 ... ok
test_legit_host_and_origin_200 ... ok
test_cgroup ... ok
test_listen_loopback_only ... ok
test_versions ... ok
test_allow_filter_still_denies ... ok
test_call_spoke_b_through_gateway ... ok
test_spoke_b_guard_still_denies ... ok
test_tools_equal_baseline ... ok
Ran 14 tests — OK
```

偽造值包含 `evil.example`、`127.0.0.1.evil.example:8770`、無埠號、錯埠號、`[::1]:8770`、`Origin: null`、`https://127.0.0.1:8770`。 另以真實 MCP 客戶端（fastmcp 4.1.8／mcp 2.3.0）做完整 `initialize`＋`tools/list`，`127.0.0.1` 與 `localhost` 都是 93 個工具（`client_handshake.txt`）。

啟動日誌無錯誤、Deprecation 或 RuntimeError。之後日誌的 `FileNotFoundError: Job not found: w2_01a_nonexistent` 是測試刻意查不存在的 job。

## 5\. `local_zero_cloud_smoke.py`

```
all_ok=true  tools_listed: create 17 / game 6 / world 5  tools_ok 28/28  zero_cloud_violations 0
llm(:8082)=true  hermes=true  world_planner_source=llm-local/iq3s
```

證據：`smoke_stdout.txt`、`smoke_report.json`、`zero_cloud_violations.jsonl`（空）。跑前 RTX 5080 為 285 MiB、0%。輸出寫到 `3d-factory/artifacts/smoke_w2_01a/`，沒有覆蓋 P3-9 的舊報告。

**範圍限制**：這支腳本以 stdio 直接啟動 `3d-factory/.venv-mcp`（fastmcp 4.1.8）的 server，**不經過 `:8770`**。它證明 Spoke B 本身沒退步，不能證明 gateway 4.2.9。gateway 端的證據是第 2、4 節：工具清單一致、`3d_game`／`3d_create` 經 gateway 實際呼叫成功、三個 Spoke B 命名空間的路徑／host 防護仍擋下。28 個工具沒有逐一經 gateway 呼叫。

## 6\. 回滾

快照：`/mnt/c/ai_tools/mcp_gw_bak_m18_w2_01a/`（整個目錄含 venv、freeze 清單、unit 與 drop-in；`SHA256SUMS.txt` 3,872 檔校驗通過）。

```sh
/mnt/c/ai_projects/agent-autonomy-lab/scripts/rollback_w2_01a_fastmcp.sh --dry-run
```

dry-run 紀錄：`rollback_dryrun_pre_upgrade.txt`、`rollback_dryrun_post_upgrade.txt`（後者正確顯示 `gateway.py`、lock 檔與快照不同）。回滾是離線的：直接搬回快照的 venv，不重新下載。**未實際執行過回滾。**

## 7\. H3 對接點

H3 不經由 `:8770`，本工單沒有改 H3 程式、DB 或 ComfyUI；`h3-studio` 維持 `active`。之後任何以 HTTP 接 `:8770` 的元件，網址須用 `127.0.0.1:8770` 或 `localhost:8770`，否則會收到 421。

## 8\. 已知限制與觀察

- 沒有實際啟動 opencode／pi-local／omp-local／claude-local／hermes-local 測試；設定檔中的網址都是 `http://127.0.0.1:8770`。  
- Spoke B 子程序啟動橫幅顯示有 FastMCP 4.2.10 可更新，推測會對外查版本（未驗證、未改）。本工單依指定停在 4.2.9。  
- `/mnt/c/ai_tools/mcp-gateway` 是沒有 remote 的本機 git repo，原本就有 P3-9 未 commit 的變更；本工單未在該 repo commit。