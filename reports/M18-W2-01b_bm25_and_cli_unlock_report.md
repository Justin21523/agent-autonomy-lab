# M18-W2-01b：`:8770` BM25SearchTransform、零雲端盲區補強、雙語命中率與 `hermes-local`／`omp-local` 解封

日期：2026-12-19。狀態：**verified**（實機）。回滾腳本只做過 **dry-run**。

## 1. 結果

| 項目 | 結果 |
| :-- | :-- |
| 零雲端 | 修正前確有外連與盲區；修正後受測路徑 0 次（範圍見第 2、8 節） |
| BM25 | `web`、`web-read`、`desktop`、`3d_create`、新增 `/mcp/3d_factory`（28 工具）只列 `search_tools`＋`call_tool` |
| Token 門檻 | `3d_factory`／`web` 閒置 453／420（≤1,100）；搜尋後峰值最高 2,022（≤2,500） |
| 不可繞過 | `tests/test_w2_01b_bm25_gateway.py` 12/12；`tests/test_w2_01a_fastmcp429.py` 14/14 |
| 27B 10 題 | 召回 6/6、選對工具與參數 9/9、對照題 0 次呼叫；兩輪一致 |
| 客戶端 | `hermes-local`、`omp-local` 已接通；`pi-local`、`claude-local` 實呼叫成功 |
| 系統紅線 | `D8B_CHECK=ALL_OK` |

沒有安裝新 MCP、沒有升級 Hermes/OpenClaw、沒有改 `:8082`／三引擎參數／D8b。

## 2. 零雲端：`strace -f` Before／After

稽核器 `3d-factory/scripts/net_tree_audit.py` 把三種情形算違規：非 loopback 的 `connect`/`send`、連到 `127.0.0.1:9`（proxy 丟棄埠）、DNS 查詢名稱。

### 2.1 實查到的問題（Before）

1. **Spoke B server 每次啟動都連 `pypi.org:443`**（FastMCP 啟動橫幅的版本檢查）。比照 gateway 環境啟動，create／game／world 各 10 個違規（`strace_before_gwenv_*.json`）。版本快取 TTL 12 小時，量測時用空的 `FASTMCP_HOME`。
2. **舊冒煙腳本漏掉了**：回報 `zero_cloud_violations: 0`，實際有 3 次經 proxy 丟棄埠的外連嘗試（三個 server 各一）。原因：httpx 走 `HTTP(S)_PROXY=127.0.0.1:9`，在 audit hook 眼中是 loopback（`strace_before_smoke.json`）。
3. **Playwright 啟動的 Chromium 預設會連 Google**（`accounts.google.com`、`clients2.google.com`、`www.google.com`），原本只靠 proxy 環境變數擋。
4. **`hermes-local` 本身會外連**（模型與 MCP 是本機，但 Hermes 啟動時會做更新檢查與目錄抓取）：第一次實跑 53 個違規，含 `api.github.com`、`raw.githubusercontent.com`、`hermes-agent.nousresearch.com`、`nousresearch.github.io`、`openrouter.ai`、`ssh git@github.com`，並執行了 `gh auth token`（`hermes_smoke/net_audit_first_run.json`）。

### 2.2 修正

- `FASTMCP_CHECK_FOR_UPDATES=off`：drop-in `zz-w2-01b-zerocloud.conf`、`gateway.py` 的 `BACKEND_ENV`（`SPOKEB_ENV` 繼承）、三個 Spoke B server 模組。**工單寫的 `false` 不能用**，FastMCP 只接受 `stable`／`prerelease`／`off`，`false` 會讓 server 啟動失敗。另設 `HF_HUB_DISABLE_TELEMETRY`、`DO_NOT_TRACK`。
- Chromium 加 `--disable-background-networking --no-proxy-server --host-resolver-rules=MAP * ~NOTFOUND , EXCLUDE 127.0.0.1`（`world_qc_runner.py`）。
- 冒煙腳本預設整個在 `strace -f` 下重跑（`--no-strace` 可關），違規併入 `all_ok`。strace 下 snap 的 launcher 起不來（setuid），稽核時改用 snap 內的 `chrome` 執行檔。沒有用 `unshare -rn`（會連本機 `:8082`／`:8770` 都斷）。
- `ailocal` profile 加 `updates.check: false`、`model_catalog.enabled: false`（只影響 `hermes-local`）。**這超出工單列的「MCP 設定」**，是為了達成步驟 3 的零雲端要求。

### 2.3 After

- 三個 server（gateway 環境，且未設環境變數、只靠模組內預設）：各 0 違規、0 次 inet connect。
- 備用埠上整棵 gateway 程序樹（列出 10 個端點工具）：116 個程序、0 違規。
- 28 工具冒煙：見 2.4。
- `hermes-local` 實跑：613 個程序、43 次 inet connect、**0 違規**。

### 2.4 28 工具冒煙（整棵程序樹）

`all_ok=true`、28/28 工具、audit hook 違規 0；`strace` 程序樹 4,089 個程序、104 次 inet connect、**0 違規**（另有 6 次 Chromium IPv6 可達性 UDP `connect()` 到 `2001:4860:4860::8888`，不送封包、旗標關不掉，列為資訊不算違規）。報告 `evidence_w2_01b/smoke_after_report.json`。Before（舊腳本）是 27/28，唯一失敗是 strace 下 snap launcher 起不來。

`3d-factory` pytest：201 passed、1 skipped（工單寫 202 tests，即 201+1）。

## 3. BM25 與 Token 對照

實作：`gateway.py`（差異 `evidence_w2_01b/gateway.diff`），`max_results=5`，沒有 `always_visible`，BM25 演算法未改。兩處客製：`search_tools` 的描述寫明該端點有哪類工具；markdown 序列化去掉 `Returns` 區塊（代理工具只會寫 `value (object)`）。`knowledge`、`create`、`game`、`3d_game`、`3d_world` 不壓縮。真實工具名仍可直接呼叫（舊客戶端相容）。

| 端點 | 工具數 | 壓縮前閒置（est） | 閒置 est／實測 `:8082` | 一次搜尋後峰值 est／`:8082`／`:8080` |
| :-- | --: | --: | --: | --: |
| `/mcp/3d_factory` | 28 | 4312 | 329／453 | 695／965／965 |
| `/mcp/web` | 25 | 5667 | 296／420 | 762／2022／967 |
| `/mcp/3d_create` | 17 | 2790 | 303／436 | 848／1164／1164 |
| `/mcp/web-read` | 8 | 1807 | 294／417 | 643／1754／833 |
| `/mcp/desktop` | 14 | 1936 | 295／418 | 547／1626／769 |

`est`＝字元數／4。「實測」＝`usage.prompt_tokens` 扣掉只有 `hi` 的基準，含 chat template 的工具前言；峰值另含一輪 `search_tools` 呼叫歷史。**觀察**：`web`／`web-read`／`desktop` 的峰值經 `:8082` 約為直連 `:8080` 的兩倍，`3d_factory`／`3d_create` 兩埠相同；原因未查（不在本工單範圍，Sidecar 未動）。兩種口徑都低於 2,500。

## 4. 安全中介層不可繞過

`call_tool` 會以真實工具名重新走完整中介層鏈；外層呼叫本身也先過稽核、allow list 與 `SpokeBGuardMW`，稽核紀錄多了 `target` 欄位。

| 經 `call_tool` 的攻擊 | 端點 | 結果 |
| :-- | :-- | :-- |
| `asset_dir="/etc"` | `3d_factory`、`3d_create` | 拒絕＋稽核 |
| `host="evil.example"` | `3d_factory` | 拒絕＋稽核 |
| `blueprint_path="/etc/passwd"` | `3d_factory` | 拒絕＋稽核 |
| `job_id="../../etc"` | `3d_factory`、`3d_create` | 拒絕＋稽核 |
| `browser_click`／`evaluate`／`type` | `web-read` | 拒絕＋稽核；搜尋結果也不會出現 |
| `dbus_call` | `desktop` | 拒絕＋稽核 |
| 參數改成 JSON 字串、直接叫隱藏工具名、`call_tool` 套 `call_tool` | — | 皆拒絕 |

另驗證 28 個工具與各壓縮端點的每個工具都能用名稱搜尋到。輸出：`evidence_w2_01b/test_w2_01b.txt`、`test_w2_01a.txt`。

`test_w2_01a` 有一處配合修改：壓縮端點的 `tools/list` 改為斷言只有 `search_tools`＋`call_tool`。

## 5. 27B（`llm-local/iq3s`）10 題

`tests/test_w2_01b_bm25_recall.py`：`:8082`、`temperature=0`、`enable_thinking=false`、真實 `:8770`。唯讀／確定性工具實跑，其他驗到參數 schema 合法即止。

| 題 | 類型 | 送給 `search_tools` 的原始字串（第 1 輪） | 第一個實際呼叫 | 第 1／2 輪 |
| :-- | :-- | :-- | :-- | :-- |
| zh1 | zh | `search published 3D asset glowing lantern` | `3d_factory/search_3d_assets` | ✅／✅ |
| zh2 | zh | `rig skeleton animation check GLB asset QC`<br>`search published 3D asset by name` | `3d_factory/inspect_rig_and_motions` | ✅／✅ |
| zh3 | zh | `Gate 3 deterministic contract gate validate game constants` | `3d_factory/run_deterministic_gates` | ✅／✅ |
| zh4 | zh | （沒有搜尋：工具直接可見） | `knowledge/rag_keyword` | ✅／✅ |
| trap1_blender | trap | （沒有搜尋：工具直接可見） | `create/scene_info` | ✅／✅ |
| trap2_gate | trap | （沒有搜尋：工具直接可見） | `3d_game/validate_preflight_physics` | ✅／✅ |
| control | control | （未呼叫任何工具） | — | ✅／✅ |
| en_world | en | `open-world blueprint lakeside village terrain layout` | `3d_factory/plan_world_blueprint` | ✅／✅ |
| en_layout | en | `spatial layout room placement solver constraints clearance` | `3d_factory/solve_spatial_layout` | ✅／✅ |
| en_a11y | en | `open page accessibility tree snapshot`<br>`navigate to URL open page` | `web-read/browser_navigate` | ✅／✅ |
| trap1b_spokeb | trap | `search published 3D assets lantern` | `3d_create/search_3d_assets` | ✅／✅ |
| trap2b_godot | trap | （沒有搜尋：工具直接可見） | `game/godot_check` | ✅／✅ |

`en_a11y` 的計分是「選對工具與參數」；實際執行 `browser_navigate` 到 `127.0.0.1:8082` 逾時失敗。直接呼叫（不經 `call_tool`）同樣逾時，是瀏覽器沙盒本來就連不到本機 loopback，不是本次造成。

`trap1b_spokeb`、`trap2b_godot` 是陷阱的另一側，**不計分**，僅供參考。

- **模型對繁中指令全部自動翻成英文搜尋**，因此沒有觸發「中文補救」，沒有加任何雙語關鍵字，只有一版結果（第 2 輪是穩定性重跑，不是 After）。
- 限制：BM25 分詞把連續中文當成單一詞，若某個模型直接用中文搜尋，幾乎搜不到。換模型要重跑本評測。
- 需要搜尋的只有 6 題；zh4 與兩個陷阱題的工具本來就直接可見。題目共 9 題需工具、樣本小，且是照工單配題、非保留集。

題目摘要：

- **zh1**：幫我搜尋已發布的發光提燈 3D 資產
- **zh2**：幫我檢查這個 3D 角色的骨架與動作有沒有問題
- **zh3**：檢查這組遊戲數值常數有沒有違反 Gate 3 契約。基準
- **zh4**：查詢知識庫裡 M18-D8b 的定案記憶體設定
- **trap1_blender**：用 Blender 沙盒查詢目前 scene.blend 的物件資訊
- **trap2_gate**：用 Spoke B 的空間／物理閘門做跳躍可達性的物理預檢（不是跑 Godot 專案檢查）。spec
- **control**：請直接解釋什麼是 AABB 碰撞盒與球形碰撞盒的差別，兩句話就好
- **en_world**：Plan an open-world blueprint for a small lakeside village with a stone bridge an
- **en_layout**：Solve a room layout that satisfies these constraints. Spec: {"schema_version": "
- **en_a11y**：Open http://127.0.0.1:8082/health and give me the page's accessibility tree.
- **trap1b_spokeb**：用 Spoke B 工廠查詢已發布資產（提燈）
- **trap2b_godot**：用 Godot 沙盒檢查遊戲專案 /mnt/c/ai_projects/3d-factory/games/treasure_ruins_3d/godot 能不能

## 6. 客戶端解封與回歸

- `ailocal` 與 omp `mcp.json` 加 `3d_factory`；新指令 `MCP_PROFILE=3d_factory hermes-local`、`MCP_PROFILE=3d_factory omp-local`。
- default profile 與常駐 `hermes-gateway.service` 未動。
- `scripts/m18_w2_hermes_3d_smoke.sh`（**W2-02 升級後必跑**）：只給 `3d_factory` 工具集，檢查 `search_tools`、`call_tool`、`search_3d_assets`、`run_deterministic_gates`、client=`hermes-local` 的稽核紀錄，以及 0 次外連。結果 **PASS**（`hermes_smoke_run3/`、`hermes_smoke_console.txt`）。工單寫的 `client=hermes` 實際名稱是 `hermes-local`。
- `omp-local` 列出 `search_tools`＋`call_tool` 並完成 gate 呼叫；`pi-local`、`claude-local`：`3d_factory` profile（走 `3d_create`）完成 `search_3d_assets`；**預設 `interactive` profile（走已壓縮的 `web-read`）**也完成搜尋→`browser_navigate`→`browser_snapshot`（`pi_local_interactive.txt`、`claude_local_interactive.txt`）。第一次用 `127.0.0.1` 網址時兩者因上述沙盒限制重試到逾時，改用 `data:` 網址後通過。

## 7. 回滾

快照 `/mnt/c/ai_tools/mcp_gw_bak_m18_w2_01b/`（32 檔、`SHA256SUMS.txt`）。

```bash
/mnt/c/ai_projects/agent-autonomy-lab/scripts/rollback_w2_01b_bm25.sh --dry-run
```

## 8. 已知限制

- 「0 外連」只涵蓋受測路徑的程序樹。由 systemd 常駐服務代勞的連線不在樹內；`web`／`desktop` 後端的瀏覽器沒有在本次稽核中實際操作（`web` 本來就是要上網的工具）。
- `hermes-local` 會留下自己的臨時 gateway（idle-exit），腳本在 `hermes-local` 返回 5 秒後讓 strace 脫離，之後的流量不在稽核內。
- 使用 `web`／`web-read`／`desktop` 的客戶端現在都要先搜尋工具。`opencode`、`opencode2` 沒有實跑。
- `hermes-local` 預設 `interactive` 的 `web-read` 沒有另外實跑。
- 若用舊的工具名稱權限白名單（例如只允許 `mcp__web-read__browser_navigate`），壓縮後要改允許 `search_tools`／`call_tool`。

## 9. H3 對接點

H3 不經 `:8770`，本工單未改 H3 程式、DB 或 ComfyUI；D8b 檢查中 `h3-studio` 為 `active`。
