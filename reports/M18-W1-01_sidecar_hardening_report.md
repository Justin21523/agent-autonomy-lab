# M18-W1-01 `:8082` Sidecar 生產級硬化與故障注入自癒驗收報告

- 完成時間：2026-12-18（本機 commit 後由 post-commit hook 同步 Drive）  
- 狀態標記（依 PRINCIPLES 區分）：Mock 故障注入 **verified**（36/36）；實機只做了**金絲雀 smoke**（純文字＋64×64 圖）與 Strata 預算鍵接受度；以下項目只有 **mock／單元層級、未在真引擎驗證**，見第 8 節。  
- 變更範圍：`/mnt/c/ai_tools/ai-llm/sidecar`（程式）、`ai-llm-sidecar.service` 的 drop-in（記憶體上限）、本專案 `tests/` 與 `reports/`。未動三引擎二進位／參數、`pi`/`opencode`/`hermes` 設定、GPU 驅動、`ai.slice`、`.sync/manifest.json`（W1-01 期間）。

## 1\. 結論

| 項目 | 結果 |
| :---- | :---- |
| Mock 故障注入（5 大場景＋遙測，共 36 個 pytest） | **Before 34 FAIL / 2 PASS → After 36/36 PASS**（連跑多次穩定） |
| 既有單元測試（`sidecar/tests`） | 29/29 OK（硬化前後皆是） |
| 影子埠 `127.0.0.1:18082` 實機金絲雀 | 純文字、串流、64×64 圖皆 200，jsonl 新欄位齊全 |
| 切換至 `:8082` | 完成；`active`、`/v1/models` 200、`:8083` 200、金絲雀 pong／Blue |
| 回滾腳本演練 | **真的執行過**並確認還原成快照（見第 7 節），之後已重新部署新版 |
| `MemoryMax` | 256M → **512M**，另加 `MemoryHigh=384M`（drop-in） |

## 2\. 步驟 0：快照與回滾

- 不可變快照：`/mnt/c/ai_tools/ai-llm/sidecar.bak_m18_w1_01/`（含 unit 副本）。  
- sidecar 目錄已 `git init`；`1d46ff2 baseline before M18-W1-01` → `f660274`（硬化）→ `addcff7`（drop-in 副本與回滾腳本修正）。  
- 一鍵回滾：`/mnt/c/ai_tools/ai-llm/sidecar/scripts/rollback_sidecar_w1_01.sh`（先把「失敗版」另存 `sidecar.failed_<時間>`，再還原檔案、還原 unit、移除本工單 drop-in、`daemon-reload`、重啟、健康檢查）。  
- 進場前清理（R9）：先備份 manifest（scratchpad），移除 manifest 內兩筆 ASCII `/` 鍵，並把 U+2044 的未追蹤 `.md` 納入追蹤（commit `92d1ea5`）。**這個清理沒有持久**，見第 10 節。

## 3\. Before / After 對照

### 3.1 可重現 Mock（`tests/test_sidecar_w1_01.py`，證據在 `reports/evidence_w1_01/`）

Before 以修改前快照跑（`SIDECAR_DIR=…/sidecar.bak_m18_w1_01`），After 以新版跑。

| 場景 | 測試數 | Before | After | Before 的實際失敗現象 |
| :---- | :---- | :---- | :---- | :---- |
| Case 1 空正文（length＋reasoning，stream／非 stream） | 2 | 2 FAIL | 2 PASS | 客戶端拿到 `content=""`，無任何救援 |
| Case 2 `<think>` 吞 `<tool_call>` | 5 | 3 FAIL | 5 PASS | 工具呼叫在 `reasoning_content` 內時完全丟失（`tool_calls=[]`）。**`content` 內未閉合 `<think>` 的 2 項舊版本來就會過**，當回歸守門 |
| Case 3 工具截斷（SSE／非 SSE、重試上限、首 chunk role） | 4 | 4 FAIL | 4 PASS | **舊版把截斷 JSON「補括號」後照送**：`{'path':'big…','content':'AAAABBBBBBBB'}` 會被當成完整檔案寫入；首個 tool chunk 無 `role` |
| Case 4 視覺（32px 縮放、2 輪窗口、像素上限、Blind-VLM、L1／L2／L3） | 8 | 8 FAIL | 8 PASS | 舊版 4K 圖原樣轉發、無窗口、400 直接透傳、無 `/api/alerts` |
| Case 5 思考預算不變量、三引擎格式、鏡像、regex 錨定 | 16 | 16 FAIL | 16 PASS | 舊版無預算轉譯；Strata 停用思考時不會移除預算鍵；`pattern` 不錨定 |
| 遙測（欄位、usage、client、session） | 1 | 1 FAIL | 1 PASS | 舊版 jsonl 無 `finish_reason` 等欄位、不要 usage |
| **合計** | **36** | **34 FAIL** | **36 PASS** |  |

原始輸出：`before_pytest.txt`／`before_junit.xml`、`after_pytest.txt`／`after_junit.xml`。

### 3.2 真實流量 Before 參考（W1-00，與 Mock 並列，不互相取代）

- `:8083` 視窗 2026-12-18 09:17–09:57，50 輪：`finish_reason=length` **7**（14%）、空正文且有 reasoning 且無 tool call **6**（12%）、HTTP 400 為 0。  
- 樣本小、單一探測客戶端（3D RPG 畫面描述），**不是 14 天基線**。  
- **新版 After 的真實流量數字目前沒有**：只在金絲雀裡跑了幾筆。需累積 jsonl 後再算（第 5 節欄位就是為此補的）。

## 4\. 實作內容

| 檔案 | 內容 |
| :---- | :---- |
| `budget.py`（新） | 預算不變量 `effective = max(0, min(requested, max_tokens − 2048))`；`none=0/low=1024/medium=2048/xhigh=6144`；`X-Agent-Phase` 優先於 `reasoning_effort`；Strata 停用思考＝**移除** `reasoning_budget_tokens`＋`reasoning_effort:"none"`＋`enable_thinking:false`（絕不傳 0）；llama.cpp 用 `thinking_budget_tokens`、vLLM 用 `thinking_token_budget`；工具 Schema `pattern` 自動錨定為 `^(?:…)$` |
| `stream_guard.py`（新） | `Turn`／`decide()` 狀態機：截斷→最多 1 次修正重試（降階 low、禁全檔 write）；`<think>` 吞噬的**已閉合** `<tool_call>` 本地合成 tool\_calls（未閉合、未知工具名一律不執行）；空正文→thinking 關閉的單次透明救援（附末段 ≤600 字元） |
| `vision_guard.py`（新） | 32px 對齊縮放（1408×768／768×1408／1024×1024，只縮不放）；UI 平坦度高→PNG、照片／3D→JPEG Q85；2 輪活圖窗口，舊圖存 `/tmp/sidecar_frames/<sha256>.jpg` 並換成路徑佔位符；40MP 像素上限（只讀檔頭，超過回 413）；Blind-VLM Linter；L1／L2／L3 自癒與 `Breaker`（5 分鐘 3 次→OPEN 60 秒） |
| `normalize.py`（改） | 新增 `strict` 模式（截斷的 tool call 丟棄並回報，不再補括號）；舊行為仍為預設，29 項舊測試不變 |
| `sidecar.py`（改） | `handle_chat` 重構：SSE 中 `content`／`reasoning_content` 即時零緩衝；含 `tool_calls` 的 chunk 與終止 chunk 暫存，`decide` 後才釋出；首個 tool chunk 補 `role:"assistant"`；影像前處理走單執行緒 executor（不阻塞事件迴圈、一次只處理一張以限制 RSS）；`/__sidecar/health` 增 `rss_kb`／`rss_peak_kb`；`SIDECAR_GUARD=off` 為緊急停用開關 |
| `tracebuf.py`（改） | `TraceStore.alert()`＋`GET :8083/api/alerts`（Blind-VLM、VLM\_CIRCUIT\_FAILOVER、救援事件） |

## 5\. 遙測欄位（sidecar jsonl，只存 metadata，不存內容）

新增：`finish_reason`、`reasoning_chars`、`content_chars`、`tool_calls_count`、`rescue_event`（多事件以 `+` 連接）、`usage{prompt_tokens,completion_tokens}`、`client`、`session`，另有 `think_budget`、`vision{…}`、`upstream_err`（上游非 200 的錯誤訊息前 200 字元）。

- **Benchmark v2 §3.0 計分來源**：`usage` 現在每筆都有。串流請求會對上游注入 `stream_options.include_usage`，**客戶端沒要求時不會看到多出的 usage chunk**；客戶端有要求時只送一個「跨重試累加」的 usage chunk。  
- 注意：被救援重試的請求，`usage` 是兩次上游呼叫的**總和**（算 Token 上限時是合理的）。

## 6\. 記憶體（RSS）

| 量測 | 結果 |
| :---- | :---- |
| 服務內連續 3 張**不同** 4K PNG（3840×2160）後 `VmHWM` | **90.2 MB**（`evidence_w1_01/rss_4k.json`） |
| 獨立程序、單張 38.5MP 雜訊 PNG（57MB）`VmHWM` | **265 MB**（JPEG 24MB 版 113 MB）（`rss_worst_case.json`） |
| 切換後服務閒置 | RSS ≈ 34 MB |

判斷：一般 4K 圖遠低於 256M，但 40MP 上限內的最壞情況單程序就 265 MB（服務內還要再加 base64 字串與請求本體），**會撞 256M**，因此依工單與補強採 `MemoryMax=512M`＋`MemoryHigh=384M`，並保留 40MP 程式內上限（不只靠 cgroup）。drop-in：`~/.config/systemd/user/ai-llm-sidecar.service.d/w1_01_memory.conf`（副本在 `sidecar/scripts/w1_01_memory.conf.dropin`）。

## 7\. 影子埠、切換與回滾驗證

1. 以 `systemd-run --user` 起影子實例 `127.0.0.1:18082`／Trace `18083`（`MemoryMax=512M`、`MemoryHigh=384M`、獨立 `logs_shadow`），不影響正在使用的 `:8082`。實機 Strata `v0145`：  
   - 純文字（非串流／串流）pong、64×64 紅圖→「Red」，皆 200（`canary_shadow_18082.json`）。  
   - 預算鍵實測（`canary_budget_shadow.json`）：`low`→`reasoning_budget_tokens=1024`、`medium`→`2048`，Strata **接受、未報錯**；推理長度 3015／4473 字元。**n=1，不足以證明 Strata 真的依預算截斷**。  
2. 確認 `:8082` 無連線（最近一筆請求是 7 小時前）後切換；切換後 `active`、`MemoryMax=536870912`、`MemoryHigh=402653184`。實機金絲雀（`canary_live_8082.json`）：pong、藍圖→「Blue」，jsonl 欄位完整。影子實例已停止（我啟動的才停）。  
3. **回滾腳本演練（實跑，`rollback_verification.txt`）**：還原後新模組不存在、health 無 `guard`、`MemoryMax=268435456`、drop-in 已移除、檔案與快照 `diff` 完全一致、`ROLLBACK OK`。演練完以 `git checkout`＋還原 drop-in 重新部署新版，並再跑 36 項測試與金絲雀全過。演練期間服務中斷約 3 秒，當時無連線。  
4. 影子實例與演練產生的暫存（`sidecar.failed_*`）已清；`logs_shadow/` 留在 sidecar 目錄（已被 `.gitignore`）。

## 8\. 誠實揭露：未驗證與行為變更

**尚未在真引擎驗證**

- Case 1／2／3 與 L1／L2／L3 都是 **Mock 注入**；真實 Strata 還沒被打出過 `image position upload failed`，也沒被打出過截斷的 tool call。  
- **L2 的 `/unload`＋`/load`**：mock 驗證了順序、`Content-Type: application/json`、無 `Origin`；但**真實 Strata 的協定與請求本體（我送 `{}`）是依 DR 文字假設的**，且在真機觸發會卸載模型，所以**刻意沒在實機跑**。第一次真的觸發前建議先讀 Strata 文件或單獨試一次。  
- vLLM（`thinking_token_budget`）與 llama.cpp（`thinking_budget_tokens`）的鍵名來自 DR-M18-1 參考碼，只有單元測試驗格式，**未對真引擎驗證**，留待實際切過去時做。  
- L3 的「導流 q6」**沒有接線**（q6 未啟動、也不切引擎）：目前熔斷＝回明確的 `503 VLM_CIRCUIT_FAILOVER`（絕不退回純文字、絕不剝圖）。已留 `--vlm-failover-port` 參數，之後 q6 可用時再接。  
- 預算實際生效程度（Strata 是否真的依 `reasoning_budget_tokens` 限長）未證實。

**行為變更（使用者可能會注意到）**

- `max_tokens ≤ 2048` 時預算必為 0＝**思考自動關閉**（不變量的直接結果；pi 預設 16384 不受影響）。  
- 截斷的 tool call 不再被「補括號後照送」；改為重試一次，仍失敗則回 `finish_reason=length`＋一行 `[sidecar]` 說明，**不執行殘缺參數**。  
- 被救援的請求會多一次上游呼叫（真實流量約 12–14% 屬此類，會增加那些請求的延遲）。  
- 串流請求注入 `include_usage`（對客戶端透明，見第 5 節）。  
- 多 choice（`n>1`）只有第 0 個 choice 受保護，其餘照舊直通。  
- 重試後串流中會先看到第 1 次的 reasoning，再接第 2 次的輸出（一個終止 chunk）。

## 9\. 502／空白狀態分類（jsonl 12-11～12-18，4,064 筆）

| 類別 | 筆數 | 判讀 |
| :---- | :---- | :---- |
| 502 | 41（12-17：36、12-18：5） | **全部**是 `iq3s`、非串流、請求本體 1.2–2.1 MB、耗時 8.9–9.9 秒（1 筆 30 秒）。**不是引擎切換**：最後一次引擎切換在 12-12 21:17，502 全在其後數天；**也不是客戶端中途斷線**（斷線不會產生帶 status 的紀錄）。這是上游直接回 502（sidecar 非 200 一律原樣轉發），內容疑似視覺大請求，但**舊版沒記錯誤訊息，原因無法確定**；新欄位 `upstream_err` 之後會留下 |
| 狀態空白 | 62 | **全部**是 `POST /v1/messages?beta=true` 的 `passthrough` 紀錄（claude-local），本來就不寫 `status`，**是紀錄設計、不是失敗** |
| sidecar 自身錯誤（`error` 列） | 0 | — |

## 10\. 步驟 3.3：`agent-autonomy-lab` 未追蹤檔與 `.sync/manifest.json`（僅建議，未改）

- **R9 在我第一次 commit 後立刻復發**：post-commit 的 sync 把 Drive 上兩份標題含 ASCII `/` 的文件又拉回來（commit `04dc2d9`），重建了巢狀目錄 `docs/DR-M18-1…Hermes/OpenClaw/`，manifest 也重新出現兩筆 ASCII `/` 鍵（目前共 14 鍵，其中 4 筆 DR-M18-1：2 筆 ASCII `/`、2 筆 U+2044）。  
- 根因在 **Drive 端**：標題含 `/` 的文件存在（`.md` 甚至有兩份不同 `drive_id`：`1u6P…`、`1qVb…`；`.html` 兩鍵共用 `1yx9…`）。只要 Drive 還有這些標題，本機怎麼清都會被拉回。  
- 建議（需你決定，我沒動）：① 在 Drive 把標題的 `/` 改成 `⁄`（U+2044）或 `-`，並刪除重複的那份 `.md`；② 之後再清本機巢狀目錄與 manifest 的 ASCII 鍵；③ 長期可請 `drive-git-sync` 在拉取時把標題的 `/` 轉成 `⁄`。  
- 另外觀察到：**同一輪 sync 把 `reports/M18-W1-00_inventory.md` 經 Google Docs 往返改寫**（表格分隔線、連結被改成 `http://M18-W1-00_inventory.json` 之類），內容大致相同但排版變了。本報告的 `.md` 也可能被同樣處理；機器可讀的 JSON／xml／txt 證據不受影響。  
- 本工單新增、待提交：`tests/test_sidecar_w1_01.py`、`reports/evidence_w1_01/`、本報告。

## 11\. 掛帳（依你的補強，未處理）

1. **Wave 2 開頭**：用 sudo 確認 `nftables.service`（inactive）與 agent-netguard 的對外白名單真的生效（L5 紅隊與 OpenClaw 沙盒的前提）。  
2. **Hermes 0.23.6→v1.0.2、OpenClaw 2026.5→2026.12**：大版本跳躍，先備份 `~/.hermes`（比照 m13）；FastMCP 4.2.7→4.2.9 風險低。  
3. **OOM 風險**：iq3s Max 47G＋ComfyUI Max 48G 超過實體記憶體，Day 8b 建 `ai.slice` 前避免 H3 與 iq3s 同時滿載。  
4. 累積真實流量後，用新 jsonl 欄位重算 `length`／空正文比例，作為真正的 After。

## 12\. H3 對接點

本工單未改 H3 程式與設定。H3 若走 `:8082`，唯一可能感知的差異是第 8 節的行為變更（尤其截斷 tool call 不再被補括號、空正文被救援）；串流 usage 注入對客戶端透明。