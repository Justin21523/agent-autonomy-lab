# M18-ENGINE-CHECK 報告（四組 LLM Profile 滿血基準、Strata 調參、RAM/VRAM 盤點、Sidecar 預算鍵實機驗證）

- 日期：2026-12-19　執行：Claude Code（Sonnet 5.5）　工作目錄：`/mnt/c/ai_projects/agent-autonomy-lab`  
- 證據：`reports/evidence_engine_check/`；腳本：`scripts/m18_engine_check_probe.py`、`m18_budget_probe.py`、`m18_strata_sweep.py`、`m18_engine_check_sudo_part.sh`  
- 備份：`/mnt/c/ai_tools/engine_check_bak_20261219/`（`strata_iq3s.json` SHA256 `aea7e59b…153af5`；另備 `strata_iq3s_max.json` `f1c5f082…8c97`）

## 0\. 結論摘要

| 項目 | 結果 | 對目標 |
| :---- | :---- | :---- |
| `iq3s` 無併發 S-Decode | 中位數 **50.5** tok/s（50.2／50.9／50.5） | ✅ ≥ 50 |
| `iq3s` 長上下文曲線 | 31.6K：49.7；74K：49.8；149K：48.6；229K：46.0 | 單調緩降 |
| `iq3s-max` S-Decode | 中位數 **49.1**（46.5 冷／49.1／50.4） | 略低於 50 |
| `iq3s-max` 長文 | 66K：52.8；135K：51.2；203K：50.4 | ✅ 全部 ≥ 50 |
| `fast` S-Decode | 中位數 **56.6** | ❌ 目標 ≥ 90（見 §5，內容相依） |
| `q6` S-Decode | 中位數 **37.5** | ❌ 目標 ≥ 40 |
| Sidecar 預算鍵：`q6` | ✅ **PASS**（reasoning 511 ≤ 512，對照 1447，`content` 非空） | W1-00 掛帳結清 |
| Sidecar 預算鍵：`fast` | ❌ **失敗**：引擎回 **HTTP 400**（V2 Model Runner 不支援 `thinking_token_budget`） | **需要 Plan B** |
| Strata 掃描（6 組） | 無三題型皆顯著勝出的組合，**維持原 `strata_iq3s.json`**（SHA256 與備份一致），未做 10 分鐘併發複驗 | 無變更 |
| 收尾 | 最終 `iq3s`，D8b 五項與四埠全 OK（`D8B_CHECK=ALL_OK`） | ✅ |

## 1\. 四組 Profile 啟動參數（唯讀盤點）

| 項目 | `iq3s` | `iq3s-max` | `fast` | `q6` |
| :---- | :---- | :---- | :---- | :---- |
| 引擎 | Strata v0145 lab（`build-gfx1201`，2026-10-18） | 同左 | vLLM **0.27.1**（`vllm-radiance` 0.9.3，pinned digest `45694209…`，podman） | llama.cpp **b9235** Vulkan（`d14ce3dab`） |
| 模型／量化 | Qwen3.8-Flash-Next GSQ-RCO **IQ3\_S**（2 檔 GGUF） | 同左 | Qwen3.8-27B **INT4 AutoRound** ＋ DFlash2 w4a16 草稿 | Qwen3.8-27B **UD-Q6\_K** |
| context 上限 | 262,144 | 262,144 | 204,800 | 131,072 |
| KV | int8；`--kv-resident` **16384** | int8；`--kv-resident` **65536** | fp8 | f16／f16 |
| 推測解碼 | `--spec 4` | `--spec 4` | DFlash2，`num_speculative_tokens=4` | `--spec-type draft-mtp --spec-draft-n-max 2` |
| 其他 | `--pool-workers 15`、`--prefill auto`、`--expert-cache auto`、`--mmap-experts`、`--prompt-cache-every 4096`、`--vram-reserve-mib 3072`、`--reasoning-effort medium`、`--vision` | 同左，`--vram-reserve-mib 3072`，env **無** `STRATA_ARENA_PIN_GIB`（Strata 預設 pin） | `max-num-seqs 2`、`max-num-batched-tokens 4854`、attention `R4D`、`gpu-memory-utilization 0.968`、prefix caching、compat shim（8080→8081） | `-b 2048 -ub 1024 -np 1 -fa on`、**`-ctxcp 8 -cram 2048`** |
| 記憶體護欄 | High 38G／Max 47G；`MemoryLow 32G`；`CPUWeight 1000`；`ai.slice` | High **35G**／Max 43G；`CPUWeight 1000`；`ai.slice` | 容器 `--memory 42G`（libpod scope，**不在 `ai.slice`**） | High 34G／Max 42G；`CPUWeight 1000`；`ai.slice` |
| 歷史基準（`ai-llm help`／工單） | 58（工單 52.9） | 60（工單 58.3） | 94（工單 90+） | 48（工單 40+） |

**`q6` 旗標確認**：實際旗標含 `-ctxcp`（值為 **8**，非工單所指的 64），**不含** `-cms 0`，**不含** `--reasoning-preserve`（`q6_flags_check.txt`）。本工單只確認、未修改。

## 2\. 四組 Profile 無併發實測（RTX 5080 閒置、無 Blender）

口徑：固定 prompt、`temperature=0`、`enable_thinking=false`、輸出 ≥ 1024 tokens（全部 run 皆 ≥ 1024），短 prompt `n=3` 取中位數，長文 `n=1`，皆用不同 salt 避開 prompt cache。`fast` 的 vLLM 沒有 server `timings`，改用 **client 端串流**：decode＝(completion\_tokens−1)／(最後一個內容 token 時間−第一個內容 token 時間)，prefill＝prompt\_tokens／TTFT（與其他三組口徑略有差異）。

### 2.1 S-Decode 與長上下文曲線（decode tok/s｜prefill tok/s）

| Profile | S-Decode 中位數 | \~32K | \~64K | \~100K | \~128K | \~200K |
| :---- | :---- | :---- | :---- | :---- | :---- | :---- |
| `iq3s` | **50.5** | 49.7｜1058（31.6K tok） | 49.8（74K，既有） | — | 48.6（149K，既有） | 46.0（229K，既有） |
| `iq3s-max` | **49.1** | — | 52.8｜919（65.7K） | — | 51.2｜1028（134.7K） | 50.4｜1043（202.6K） |
| `fast` | **56.6** | 64.7｜1582（33.3K） | 56.8｜1452（65.7K） | — | 52.5｜1232（132.4K） | — |
| `q6` | **37.5** | 37.5｜731（33.3K） | 35.2｜638（65.7K） | 33.8｜561（100.8K） | — | — |

`iq3s` 的 74K／149K／229K 三點沿用工單提供的既有數據，本次未重測；本次補的是 \~32K。

### 2.2 RAM／VRAM 用量與 `ai.slice 54G`＋`ComfyUI 9G` 併存評估

RAM＝該 Profile cgroup 的 `memory.current`（含 mmap／page cache）；VRAM＝R9700 `mem_info_vram_used`（引擎啟動即預配置，四組皆約 29–30.5 GiB，不隨 context 增長）。

| Profile | 閒置 RAM | 長文峰值 RAM | R9700 VRAM | `MemoryHigh` 觸發 | 併存評估（ai.slice 可用 54G − ComfyUI 9G ≈ 45G，再扣 mcp-gateway 約 3.3G、sidecar） |
| :---- | :---- | :---- | :---- | :---- | :---- |
| `iq3s` | 27.0 GiB | 27.7 GiB（32K）；D8b 併發峰值 37.8 | 30.5 GiB | 0 | **可併存**（現行，D8b 實測 ai.slice 峰值 44.9 GiB） |
| `iq3s-max` | 35.0 GiB | **35.0 GiB（頂在 `MemoryHigh=35G`）** | 30.5 GiB | **4,458 次**（量測期間 98→4,458） | **RAM 不足以保證併存**：mmap 工作集被護欄壓住並持續回收，ComfyUI 9G ＋其他 ≈ 47G，已逼近 `ai.slice` `MemoryHigh 50G`；且 `ai-llm` 護欄本來就要求 5080 側閒置（獨占模式）。 |
| `fast` | 24.8 GiB | 24.9 GiB | 29.0→30.1 GiB | 0（容器 cgroup 無 High） | **RAM 可行**：24.9＋9＋3.3 ≈ 37G \< 50G。但容器目前在 `user.slice` 底下的 libpod scope，**不受 `ai.slice` 的 `MemoryLow`／`MemoryMax` 管**；要併存須先決定是否納管（另案）。 |
| `q6` | **0.4 GiB**（page cache 被主動丟棄） | 13.7 GiB（100K） | 30.5 GiB | 0 | **RAM 最寬鬆**：最壞 13.7＋9＋3.3 ≈ 26G。但 `engine-switch` 對 q6 另有「h3-studio 必須停止」的政策護欄，與 RAM 無關。 |

R9700 與 RTX 5080 是獨立 VRAM，VRAM 不構成併存衝突。

## 3\. Sidecar `:8082` 思考預算鍵實機驗證（結清 W1-00 掛帳）

方法：同一複雜推理 prompt（五人座位邏輯題），`temperature=0`，開啟思考，`model=qwen-local`（避免 Sidecar 注入 profile 預設），`max_tokens=8192`（`effective = min(budget, max_tokens−2048)`，故 512 不被吃掉）。對照組不設預算，測試組 `thinking_budget_tokens=512`。reasoning tokens 以引擎 `/tokenize` 計算 `reasoning_content`。

| 引擎 | 組別 | reasoning tokens | completion tokens | `content` 非空 | 結果 |
| :---- | :---- | :---- | :---- | :---- | :---- |
| `q6`（llama.cpp，轉成 `thinking_budget_tokens`） | 對照（無預算） | 1,447 | 2,406 | ✅ |  |
|  | 測試（budget=512） | **511** | 2,669 | ✅（4,507 字） | ✅ **PASS**：≤ 512，約為對照的 35%，確為預算鍵壓住 |
| `fast`（vLLM，應轉成 `thinking_token_budget`） | 對照（無預算） | 1,565 | 2,389 | ✅ |  |
|  | 測試（budget=512） | — | — | — | ❌ **HTTP 400** |

**`fast` 失敗細節**：Sidecar 轉譯是對的（jsonl：`fixes=["budget_vllm_512"]`、`think_budget=512`），是**引擎拒收**：`thinking_token_budget is not yet supported by the V2 model runner. Run vLLM with VLLM_USE_V2_MODEL_RUNNER=0`。直接送 `:8080` 同樣 400。

**影響範圍比預算鍵更廣**（`budget_fast_supplement.json`，皆經 `:8082`）：

| 請求 | 結果 |
| :---- | :---- |
| `reasoning_effort=low` | 400 |
| `model=llm-local/fast`（無任何鍵；profile 預設 effort=low） | 400 |
| `reasoning_effort=none` | 200 |
| `enable_thinking=false` | 200 |

也就是：在 `fast` 上，只要請求落在「有思考預算」的路徑（含 `llm-local/fast` 的預設值），就會 400。`budget.py` 的 vllm 分支永遠送 `thinking_token_budget`，是 W1-01 只做 mock 驗證而未在真引擎上驗證的缺口。

### Plan B 建議（需要，針對 `fast`；`q6` 不需要）

1. **（建議，最小改動）Sidecar 對 `fast`／`fast-mx` 後端不送 `thinking_token_budget`**，改用 `reasoning_effort` 對應的 `chat_template_kwargs`（`reasoning_effort` 已由 `--default-chat-template-kwargs` 與 `ctk["reasoning_effort"]` 處理），再由 Sidecar 既有的 `stream_guard`／`lower_thinking` 做兜底；並補一條真引擎迴歸測試（對三個引擎各送一次含預算的請求）。  
2. 或在 `ai-llm-fast.service` 加 `Environment=VLLM_USE_V2_MODEL_RUNNER=0`，讓引擎真正支援預算鍵。但這會換掉 runner，**必須重量 S-Decode／長文／穩定性**，不建議在未驗證前套用。  
3. 在 1 或 2 落地前，**避免用 `llm-local/fast` 搭配思考**；`opencode`／`pi` 等指向 `fast` 的 profile 可能受影響。

## 4\. `iq3s` Strata 參數掃描（6 組，上限 10 組）

方法：`--spec ∈ {2,3,4,6}`（`--pool-workers 15`）；最佳 `--spec`＝2 後再掃 `--pool-workers ∈ {8,12}`。每組重啟 `ai-llm-iq3s`、2 次丟棄暖機、再測三題型各 `n=3`（`temperature=0`、`enable_thinking=false`、`max_tokens=1024`，全部 run 皆達 1024 tokens）。數值為 `predicted_per_second` 中位數（tok/s）。

| `--spec` | `--pool-workers` | 程式碼 | 繁中散文 | JSON | 三題平均 | RAM 峰值 GiB | `MemoryHigh` 觸發 |
| :---- | :---- | :---- | :---- | :---- | :---- | :---- | :---- |
| **4（現行）** | **15** | 47.2 | 40.5 | 64.7 | **50.80** | 22.6 | 0 |
| 2 | 15 | 48.5 | 43.4 | 64.4 | 52.10 | 38.0 | 3,632 |
| 3 | 15 | 47.6 | 41.8 | 60.7 | 50.03 | 38.0 | 3,360 |
| 6 | 15 | 52.1 | 42.7 | 59.3 | 51.37 | 37.8 | 0 |
| 2 | 8 | 50.0 | 40.7 | 65.1 | 51.93 | 30.3 | 0 |
| 2 | 12 | 53.2 | 43.0 | 62.4 | 52.87 | 29.2 | 0 |

判讀（誠實記帳）：

- 最高的 `spec 2／pool 12` 比現行高 **\+2.1 tok/s（+4%）**，程式碼 \+6.0、散文 \+2.5，但 **JSON −2.3**，**不是三題型皆提升**；採用門檻（顯著勝過、三題型皆升）**未達成**。每格只有 n=3，差距落在雜訊與重啟後暖機狀態的範圍內，不能當作穩定改善。  
- 這是調參集，沒有保留集；不宣稱泛化。  
- **RAM 欄位不可跨組比較**：基準組是服務重啟後第一組（page cache 尚未長滿，22.6 GiB），後面組別累積到 `MemoryHigh 38G` 而被節流（`spec 2/15`、`spec 3/15` 各有數千次 `high` 事件），這兩組速度可能被略微壓低。  
- **處置**：不做 10 分鐘併發複驗，**`strata_iq3s.json` 維持原狀**，掃描結束後已還原並以 SHA256 與備份比對一致（`sweep.json` 的 `restored.sha_equal_backup=true`）。要把併發 47.7 推到 50，這 6 組沒有提供可用的槓桿；Plan B（CCD 隔離）仍是後續選項。

## 5\. 為何 `fast` 只有 56.6 tok/s（journal 線索，未改任何設定）

證據：`fast_vllm_log_clues.txt`。

- **DFlash2 確實啟用**：`Resolved architecture: DFlash2DraftModel`、`speculative_config=…method='dflash'…num_spec_tokens=4`。  
- **速度取決於草稿接受率，與內容強烈相關**（引擎 `SpecDecoding metrics`）：重複性高的 log 型 prompt 接受率 **96.6%**（平均接受長度 4.86，引擎生成 106 tok/s）；自然散文接受率約 **41.6–48.5%**（平均接受長度 2.7–2.9）。我們統一的長篇散文 prompt 屬於後者，因此是 56.6；長文曲線用的 log 型 prompt 接受率高，所以 33K 反而 64.7。**歷史 90+ 應該是在高接受率內容上量的**（此為從 log 推論，未用程式碼 prompt 另行實測）。  
- **草稿設定偏保守**：log 警告「DFlash2 checkpoint 訓練時 `block_size=8`（7 個 speculative tokens），這次只要求 4，接受率會低於 checkpoint 能力」；另警告 `max_num_scheduled_tokens=4848`（由 `max-num-batched-tokens 4854` 推得）「可能導致次佳效能」。  
- **引擎用 V2 Model Runner**（`Using V2 Model Runner`）；啟動時即警告 V2 不支援 `thinking_token_budget`，這就是 §3 的 400。unit 內沒有設 `VLLM_USE_V2_MODEL_RUNNER`。

## 6\. 與歷史基準差異與可能原因

| Profile | 歷史 | 本次 | 說明 |
| :---- | :---- | :---- | :---- |
| `iq3s` | 52.9（工單）／58（`ai-llm help`） | 50.5 | 與 D8b 的 50.3 一致；歷史數字的 prompt 與記憶體隔離前條件不同 |
| `iq3s-max` | 58.3／60 | 49.1（長文 ≥ 50.4） | 首跑 46.5 為冷啟動；\*\*`memory.current` 頂到 `MemoryHigh 35G` 並被持續節流（4,458 次）\*\*是可疑主因，護欄值是 2026-11-20 以峰值 27.8 GiB 估算的，現在 `--kv-resident 65536` 的工作集已超過。**尚未驗證因果**，建議另案放寬 `memguard.conf` 後重量 |
| `fast` | 90+／94 | 56.6 | 內容相依，見 §5 |
| `q6` | 40+／48 | 37.5 | 本機 unit 為 `-ctxcp 8 -cram 2048`、`-ub 1024`、`spec-draft-n-max 2`（M15S1B／M40C2 定案值）；缺 `-cms 0 -ctxcp 64 --reasoning-preserve`，是否影響速度未測 |

## 7\. 收尾狀態（`D8B_CHECK=ALL_OK`）

最終 `iq3s`；`ai-comfyui` 含 `--cache-none` 且 `MemoryHigh=9663676416`；`ai.slice MemoryMax=57982058496`；五層 `memory.low=34359738368`；`CPUWeight` `ai-llm-iq3s=1000`、`mcp-gateway=50`；`:8080`／`:8082`／`:8188`／`:8770` 皆在監聽；`h3-studio` active。未更動任何 unit 或 drop-in；`strata_iq3s.json` 位元組不變。

過程中的偏離／事件如實記錄：

- 首次執行 `m18_engine_check_sudo_part.sh` 因先停 ComfyUI 被 `engine-switch` fail-closed 拒絕（未量到任何數據、已自動復原）；修正腳本後重跑成功。  
- `iq3s-max` 沒有 `engine-switch` 支援，是用 `ai-llm iq3s-max` 切換（其護欄要求 `h3-studio` 停止、ComfyUI 行程不存在）；`q6` 時 ComfyUI 保持運行且佇列確認為空。  
- 這段期間 `h3-studio`／ComfyUI 各被停過一段時間，已恢復。

## 8\. 建議後續（不在本工單範圍）

1. **修 Sidecar `fast` 預算鍵 400**（Plan B 方案 1），並補真引擎迴歸測試——這是 W1-01 掛帳的真實缺陷，會影響 `llm-local/fast`。  
2. 評估 `iq3s-max` 的 `memguard.conf`（`MemoryHigh 35G`）是否放寬，再重量其 S-Decode。  
3. `q6` 旗標（`-cms 0 -ctxcp 64 --reasoning-preserve`）是否要補，需先確認這組旗標的來源與預期效益。  
4. `CURRENT_STATE.md` 依指示**暫不修改**，待雙架構師驗收後一併定案。