# M18-ENGINE-TUNE 報告（三引擎調校、`fast` 納管 `ai.slice`、`engine-switch` 停機護欄修正）

- 日期：2026-12-19　執行：Claude Code（Sonnet 5.5）；階段 2 的 sudo 腳本由 Justin 在 Konsole 執行。  
- 證據：`reports/evidence_engine_tune/`  
- 快照：`/mnt/c/ai_tools/engine_tune_bak_20261219/`　回滾：`scripts/rollback_engine_tune.sh`（先 `--dry-run`）  
- 量測口徑（本工單的速度數字）：暖機 1 次丟棄、正式 `n=3` 取中位數、`temperature=0`、`enable_thinking=false`、輸出上限 2048（長上下文為 1024、`iq3s-max` 短題為 1536）。`fast` 的速度由 vLLM `/metrics` 計算，`q6`／`iq3s-max` 用 server `timings`。

## 0\. 結論

| 子項目 | Before | After | 判定 |
| :---- | :---- | :---- | :---- |
| 1\. `engine-switch` | ComfyUI 已停仍拒絕切換 | 確認已停才放行，其餘仍 fail-closed | 採用 |
| 2\. `fast` 基準／`spec 4→7` | `spec=4`：寫碼 98.1、散文 46.1 | `spec=7`：寫碼 109.1、散文 38.4 | **不採用**，維持 4 |
| 3\. `fast` 納入 `ai.slice` | 容器在 `user.slice` | 容器在 `ai.slice`，速度無退化 | 採用 |
| 4\. `q6` 基準／考古／契約 | 37.5（散文類 prompt）；`q6` 契約未測 | 寫碼 48.6；散文 35.5；契約 11/11 PASS | 寫碼達標；旗標不動 |
| 5\. `iq3s-max` 護欄 | 35G／43G，`high` 事件約 4,400 次 | 44G／50G，`high_delta=0`，S-Decode 51.5 | 採用（drop-in 保留） |

**讀數字時的限定**：`q6` 與 `fast` 的「達標」只限**程式碼／工具呼叫**內容。舊基準 37.5（`q6`）、56.6（`fast`）是散文類固定 prompt；同一 prompt 本次量到 37.5 與 57.4，引擎本身**沒有變快**。`q6` 的散文組仍低於 40。

## 1\. `engine-switch` 停機護欄

|  | 行為 |
| :---- | :---- |
| Before | `gpu-lease` 回報 `ComfyUI /queue: down` 一律拒絕切換，即使 `ai-comfyui` 已停 |
| After | 僅在「unit 為 `inactive`／`failed`」且「沒有 ComfyUI 行程」且「`:8188` 沒人監聽」時視為安全閒置；active 連不上、佇列非空、判斷不出來都照舊拒絕 |

- 證據：`tests/test_engine_switch_guard.py`（stub 情境測試）新版 9/9 通過；舊版快照只在「已停」情境失敗。  
- 實機：本工單多次用新版 `engine-switch` 切換（`iq3s`／`fast`／`q6`）。

## 2\. `fast` 題組基準與單一變因 `num_speculative_tokens 4→7`

程式碼組：W1-02 ADR 任務（工具呼叫）、寫模組、改整檔；散文組：英文手冊、中文長文。

| 題目 | `spec=4` tok/s（接受率） | `spec=7` tok/s（接受率） | 變化 |
| :---- | :---- | :---- | :---- |
| `adr_toolcall` | 98.05（89.0%） | 109.96（77.8%） | \+12% |
| `py_module` | 98.23（87.5%） | 109.06（76.0%） | \+11% |
| `file_edit` | 95.66（86.6%） | 101.14（70.8%） | \+6% |
| **程式碼組中位數** | **98.05** | **109.06** | **\+11%** |
| `manual_en` | 57.35（40.8%） | 49.53（26.8%） | −14% |
| `essay_zh` | 34.88（15.0%） | 27.23（8.3%） | −22% |
| **散文組中位數** | **46.12** | **38.38** | **−17%** |

- 採用條件是散文退化 ≤5%，不符，**已還原為 4**。  
- 證據：`fast_base_spec4.json`、`fast_base_spec4_adr.json`、`fast_spec7.json`。  
- 偏離：`fast_base_spec4.json` 裡的 `adr_toolcall` 無效（模型只呼叫 `run_shell ls`，45 tokens）。拿掉 `run_shell`、只留 `write_file` 後重測（`_adr.json`），`spec=7` 用同一修正版。  
- Sidecar jsonl 只有中繼資料、沒有 prompt 原文，因此「真實流量」以固定題組代替。  
- `max_num_batched_tokens`（4854）依工單未改。引擎曾警告 `max_num_scheduled_tokens=4848` 可能非最佳，留作後續單一變因。

## 3\. `fast` 容器納管 `ai.slice`

唯一改動：`ai-llm-fast.service` 的 `ExecStart` 加 `--cgroup-parent=ai.slice`。

|  | Before | After |
| :---- | :---- | :---- |
| 容器 libpod scope | 在 `user.slice`，不受 `ai.slice` 管 | `ai.slice/libpod-9111….scope` |
| `memory.current` | 不計入 `ai.slice` | 5,480,542,208 bytes（約 5.1 GiB，剛載入） |
| `py_module` tok/s | 98.23 | 98.16 |
| `manual_en` tok/s | 57.35 | 57.33 |

- 證據：`fast_slice.json`、`fast_slice_cgls.txt`。  
- 限制：unit 的 `CPUWeight=1000` 不套用到 libpod scope。長時間併發（`fast`＋ComfyUI＋Blender）未壓測。

## 4\. `q6` 基準、旗標考古、實機契約

### 4.1 速度

| 題目 | tok/s 中位數 | MTP 接受率 |
| :---- | :---- | :---- |
| `adr_toolcall` | 48.57 | 92.55% |
| `py_module` | 47.79 | 90.08% |
| `file_edit` | 49.62 | 96.77% |
| **程式碼組** | **48.57** | **92.55%** |
| `manual_en` | 37.48 | 60.05% |
| `essay_zh` | 33.58 | 48.34% |
| **散文組** | **35.53** | **54.2%** |

Before：37.5（ENGINE-CHECK，散文類 prompt）。`draft-mtp`（`n_max=2`）由 journal 確認啟用。證據：`q6.json`、`q6_mtp_journal.txt`、`q6_acceptance_journal.txt`。

### 4.2 旗標考古

|  | 內容 |
| :---- | :---- |
| 現行 | `-ctxcp 8 -cram 2048 -ub 1024 --spec-draft-n-max 2` |
| `b9235 --help` | 支援 `-ctxcp`（預設 32）、`-cram`、`-cpent`；**沒有** `-cms`、`--reasoning-preserve` |
| `hf3u_q6_ctxcp0_*` | 一次因 `OWNER_ACK_MISSING` 未送出載入；一次 `-ctxcp 0` 診斷在第二個請求因功耗 370 W 中止，沒有可用速度數據 |
| 處置 | 寫碼已 ≥40，**不改任何旗標** |

### 4.3 實機契約（W1-01b 最後一格）

|  | Before | After |
| :---- | :---- | :---- |
| `q6` 整套契約 | 未實測（只有 mock；預算鍵單項在 ENGINE-CHECK 通過） | **11/11 PASS**，0 次 400／上游錯誤 |
| `budget=512` | — | reasoning 511 tokens（對照 1,447），串流與非串流皆有 `content` |

證據：`q6_contract.json`、`q6_contract.log`。至此 `iq3s`、`fast`（W1-01b）、`q6`（本工單）三引擎實機契約皆通過。`iq3s-max` 沒有單獨跑契約。

## 5\. `iq3s-max` 記憶體護欄放寬

新增 `ai-llm-iq3s-max.service.d/zz-tune-memguard.conf`：`MemoryHigh=44G`、`MemoryMax=50G`。`iq3s` 與 `ai.slice 54G` 未動。

| 項目 | Before（35G／43G） | After（44G／50G） |
| :---- | :---- | :---- |
| `memory.events` `high` | 量測期間 98→4,458 | **0→0** |
| RAM `memory.current` | 頂在 35.0 GiB | 36.9～41.3 GiB |
| S-Decode | 49.1（46.5 冷／49.1／50.4） | **51.5**（51.5／51.5／51.6） |
| 約 65K | 52.8（n=1） | 52.3（51.6／53.6／52.3） |
| 約 130K | 51.2（n=1） | 51.7（52.6／51.7／50.2） |
| 約 200K | 50.4（n=1） | 50.2（51.2／50.2／**46.7**） |

- 各長度**中位數**皆 ≥50.2；200K 有一次單跑 46.7。  
- **能確認的**：護欄節流消失，`oom_kill=0`。  
- **不能確認的**：速度提升幅度。舊量測沒有單獨暖機、長文只有 n=1；長上下文前後基本持平，S-Decode 的 \+2.4 不能全歸因於護欄。工單期望的 55–58+ 沒有出現。  
- `iq3s-max` 仍是獨占模式（5080 側須閒置）；放寬後的工作集加上 ComfyUI 9G 可能超過 `ai.slice` `MemoryHigh 50G`。  
- 證據：`iq3smax.json`、`sudo_part.log`。

## 6\. 備註：`W1-01b` 中 `fast` `budget=512` 為何多 3 秒

核對 `:8082` jsonl（`w1_01b_budget512_jsonl_excerpt.jsonl`）：

|  | 對照（無預算） | `budget=512` |
| :---- | :---- | :---- |
| 時間 | 24,975 ms | 27,997 ms（+3.0 s） |
| `completion_tokens`（多次呼叫加總） | 2,389 | 2,639（+250） |
| `content` 字元 | 2,044 | 5,180 |
| 上游呼叫 | 1 | 2（截斷＋救援） |

- 多出的時間可由**實際生成量**解釋：思考只用 512 tokens，救援呼叫另生成約 2,100 tokens 的較長正文，總量比對照多 250 tokens，再加第二次呼叫的 prefill（`prompt_tokens` 611，對照 144）。  
- 沒有看到上游空跑的跡象。「截斷後引擎確實停止生成」仍只有間接證據（同 W1-01b §8）。

## 7\. 收尾狀態

- 引擎 `iq3s`；`ai-comfyui`、`h3-studio` active；`D8B_CHECK=ALL_OK`（`d8b_check_after_sudo_part.txt`：D8b 五項與四埠）。  
- D8b 定案值未變。

## 8\. 掛帳

1. `claude-local`（`/v1/messages`，原樣透傳）在 `fast` 上**沒有思考預算保護**；Wave 4 考前視需求補齊。  
2. `fast` 併發長時間壓測（納管後）、`max_num_batched_tokens` 單一變因。  
3. 32K 內併發 47.7 → 50 的差距（D8b）本工單未處理。

## H3 對接點

埠號與 API 不變，H3 程式與資料未改。`engine-switch` 在 ComfyUI 已停時可正常切換；`fast` 現在計入 `ai.slice 54G`，與 H3 渲染併存時受同一上限管理。量測期間 `h3-studio` 與 ComfyUI 曾暫停，已恢復。

## 回滾

`scripts/rollback_engine_tune.sh` 會還原 `engine-switch`、`ai-llm-fast.service`，並移除 `iq3s-max` drop-in（**三項一起退**，含停機護欄修正）。`--dry-run` 已通過，未實際執行回滾。