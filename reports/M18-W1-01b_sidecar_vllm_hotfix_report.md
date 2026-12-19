# M18-W1-01b 報告：`:8082` Sidecar 引擎能力表熱修（`fast` 400）＋實機契約測試

- 日期：2026-12-19　執行：Claude Code（Sonnet 5.5）  
- 結果：**`fast` 的 400 已修復**，正式實例上 `fast` 與 `iq3s` 實機契約全部 PASS，聊天請求 0 次 400；`q6` 本輪未實測。  
- 未動：`vllm-radiance` 容器（未設 `VLLM_USE_V2_MODEL_RUNNER`）、Strata／`q6` 參數、`ai.slice`／`9G`。  
- 快照：`/mnt/c/ai_tools/ai-llm/sidecar.bak_m18_w1_01b/`（33 檔，`SHA256SUMS.txt`）。證據：`reports/evidence_w1_01b/`。

## 1\. 引擎能力表（`budget.py` 的 `ENGINE_CAPS`）

| 後端 | Profile | 上游思考預算 | Sidecar 行為 |
| :---- | :---- | :---- | :---- |
| `strata` | `iq3s`、`iq3s-max` | 支援：`reasoning_budget_tokens` | 維持原狀；停用思考時移除該鍵並送 `enable_thinking: false` |
| `llama_cpp` | `q6`、`cydonia` | 支援：`thinking_budget_tokens` | 維持原狀 |
| `vllm` | `fast`、`fast-mx` | **不支援** | 任何預算鍵都不上送（含客戶端自帶的，`scrub()`）；保留 `chat_template_kwargs.reasoning_effort`／`enable_thinking`；由 Sidecar 在串流中截斷 |

### 截斷與救援（`vllm`）

- 上游帶 `stream_options.continuous_usage_stats`，以**引擎回報的 token 數**判定；沒有 usage 時退回字元估算（CJK 1 字＝1 token，其餘 4 字元＝1 token，只有 mock 驗過）。  
- 只在還沒出現任何 `content`／tool call 時截斷；一旦開始回答就不切。  
- 達標即關閉上游連線，走既有 `REASONING_EXHAUSTED_CONTENT` 收尾（`enable_thinking: false`＋思考尾段 ≤600 字元重送一次）。jsonl 事件 `reasoning_budget_capped+empty_content_rescue`，另記 `think_cap`。  
- 非串流客戶端：內部改走上游串流後組回 `chat.completion`；回傳的 `reasoning_content` 是截斷前那段思考，`usage` 是兩次嘗試加總。  
- 救援回空或上游失敗時回一段 `[sidecar]` 說明文字（HTTP 200、content 非空），只有 mock 驗過。  
- 工具截斷重試用掉一次重試後，若又超預算，仍會再做一次救援（單一請求上游最多 3 次）。

## 2\. 測試

| 項目 | 結果 |
| :---- | :---- |
| 改前基線 | `sidecar/tests` 29 PASS、`tests/test_sidecar_w1_01.py` 36 PASS |
| 改後 | 29 PASS、**57 PASS**（36＋新增 21） |
| 新版測試跑舊版快照 | 18 失敗、39 通過（`mock_before_oldcode.txt`） |

改了一條既有斷言：`test_case5_engine_formats[vllm]` 原本要求送出 `thinking_token_budget`，那正是造成 400 的行為，改為斷言不得送出任何預算鍵。

## 3\. 部署

影子實例（`:18082`／`:18083`）上 `iq3s`、`fast` 契約先 PASS（`shadow_*.log`），再重啟 `ai-llm-sidecar.service`（14:45:06，`ai.slice`、`MemoryHigh` 384M、`MemoryMax` 512M 不變），`:8082`／`:8083` 健康。

## 4\. 實機契約（正式 `:8082`）

可重複執行：`python3 tests/test_sidecar_live_engine_contract.py [--engine current|iq3s|fast|q6|all] [--url … --log-dir …]`。**之後改 Sidecar 必跑**（pytest 需 `SIDECAR_LIVE=1`，否則 skip）。

### `fast`

| 案例 | HTTP | content 字元 | reasoning 字元 | tool\_calls | 秒 |
| :---- | ----: | ----: | ----: | ----: | ----: |
| `effort_none` | 200 | 67 | 0 | 0 | 0.2 |
| `enable_thinking_false` | 200 | 67 | 0 | 0 | 0.2 |
| `effort_low` | 200 | 6421 | 2316 | 0 | 38.5 |
| `effort_low_stream` | 200 | 6421 | 2316 | 0 | 38.6 |
| `effort_medium` | 200 | 5797 | 4412 | 0 | 46.5 |
| `profile_default` | 200 | 6421 | 2316 | 0 | 38.6 |
| `budget_512_profile` | 200 | 5180 | 1253 | 0 | 28.0 |
| `tool_call_low` | 200 | 0 | 110 | 1 | 1.1 |
| `control_no_budget` | 200 | 2044 | 3333 | 0 | 25.0 |
| `budget_512` | 200 | 5180 | 1253 | 0 | 28.0 |
| `budget_512_stream` | 200 | 5180 | 1253 | 0 | 28.0 |

### `iq3s`

| 案例 | HTTP | content 字元 | reasoning 字元 | tool\_calls | 秒 |
| :---- | ----: | ----: | ----: | ----: | ----: |
| `effort_none` | 200 | 36 | 0 | 0 | 1.3 |
| `enable_thinking_false` | 200 | 36 | 0 | 0 | 0.5 |
| `effort_low` | 200 | 2239 | 2573 | 0 | 50.9 |
| `effort_low_stream` | 200 | 2466 | 2618 | 0 | 42.5 |
| `effort_medium` | 200 | 1524 | 4941 | 0 | 53.0 |
| `profile_default` | 200 | 1541 | 4904 | 0 | 42.9 |
| `budget_512_profile` | 200 | 2089 | 1452 | 0 | 25.5 |
| `tool_call_low` | 200 | 0 | 130 | 1 | 7.0 |

說明：工單寫「low（512）」，但現行 `budget.py` 的 `low`＝**1024**；因此 `low` 與顯式 `budget=512` 兩種都測了。

```
compare: {"control_no_budget": {"reasoning_tokens": 1565, "reasoning_chars": 3333, "content_chars": 2044, "status": 200, "wall_s": 25.0}, "budget_512": {"reasoning_tokens": 512, "reasoning_chars": 1253, "content_chars": 5180, "status": 200, "wall_s": 28.0, "le_budget": true, "clearly_shorter": true}, "budget_512_stream": {"reasoning_tokens": 512, "reasoning_chars": 1253, "content_chars": 5180, "status": 200, "wall_s": 28.0, "le_budget": true, "clearly_shorter": true}}
log: {"requests": 11, "non_200_or_upstream_err": 0, "http_400": 0, "rescue_events": ["reasoning_budget_capped+empty_content_rescue", "reasoning_budget_capped+empty_content_rescue", "reasoning_budget_capped+empty_content_rescue", "reasoning_budget_capped+empty_content_rescue", "reasoning_budget_capped+empty_content_rescue", "reasoning_budget_capped+empty_content_rescue", "reasoning_budget_capped+empty_content_rescue"], "think_cap": [{"budget": 1024, "tokens": 1025, "measured_by": "usage"}, {"budget": 1024, "tokens": 1025, "measured_by": "usage"}, {"budget": 2048, "tokens": 2050, "measured_by": "usage"}, {"budget": 1024, "tokens": 1025, "measured_by": "usage"}, {"budget": 512, "tokens": 512, "measured_by": "usage"}, {"budget": 512, "tokens": 512, "measured_by": "usage"}, {"budget": 512, "tokens": 512, "measured_by": "usage"}]}
[fast] PASS
log: {"requests": 8, "non_200_or_upstream_err": 0, "http_400": 0, "rescue_events": [], "think_cap": []}
[iq3s] PASS
```

## 5\. `fast` `budget=512` 對照（`m18_budget_probe.py` 同一道五人座位題，`temperature=0`）

| 組別 | reasoning tokens（`/tokenize`） | reasoning 字元 | content 字元 | 秒 | 結果 |
| :---- | ----: | ----: | ----: | ----: | :---- |
| 開思考、不設預算 | 1565 | 3333 | 2044 | 25.0 | 對照（與 ENGINE-CHECK 的 1565 相同） |
| `budget=512`（非串流） | **512** | 1253 | 5180 | 28.0 | ✅ ≤512，為對照的 33% |
| `budget=512`（串流） | **512** | 1253 | 5180 | 28.0 | ✅ |

jsonl `think_cap`：`budget=512, tokens=512, measured_by=usage`；`low` 1025／1024、`medium` 2050／2048（超出 1～2 tokens，來自推測解碼一次多 token）。

**代價**：被截斷的請求等於打兩次上游；本題總時間 28.0 s，比不設預算的 25.0 s 久，回答也較長。預算的作用是防止思考失控，不是加速。

## 6\. `q6`

本輪**未實測**（需先停 `h3-studio`，要 sudo，不中斷自動化）。預算鍵已於 `M18-ENGINE-CHECK` 實測 511 ≤ 512 PASS（0 次 400）；本輪 `q6` 路徑只有 mock 覆蓋。需要時：停 `h3-studio` 後 `--engine q6`。

## 7\. 收尾與回滾

- 引擎已切回 `iq3s`；`D8B_CHECK=ALL_OK`（`d8b_check.txt`：D8b 五項、四埠、`h3-studio` active）。  
- 回滾：`scripts/rollback_sidecar_w1_01b.sh`（先 `--dry-run`）。改後 dry-run 列出 3 個會還原的檔案（`budget.py`、`sidecar.py`、`stream_guard.py`），快照完整性 OK；**未實際執行回滾**。回滾會讓 `fast` 的 400 回來。  
- Sidecar 本地 git（無 remote）另有一個 commit。

## 8\. 已知限制

1. `/v1/messages`（`claude-local`）是原樣透傳，在 `fast` 上**沒有**思考預算。  
2. `n>1`，或非串流且要 `logprobs` 時，不做截斷（jsonl 記 `budget_cap_skipped_n_or_logprobs`）。  
3. 「截斷後引擎有停止生成」只有**間接證據**：`fast` 期間引擎日誌沒有任何 `Running: 2` 取樣（10 秒一次；14:38–14:45 共 62 次）；vLLM 的 `abort` 計數器維持 0，不能當證據。  
4. 契約只驗 HTTP 200、`content` 非空、預算長度，**沒有檢查解題答案是否正確**。  
5. 引擎日誌有 6 筆 `POST /tokenize` 400：量測腳本先試 llama.cpp 格式再退回 vLLM 格式，不經 Sidecar，不是聊天請求。

## H3 對接點

Sidecar 介面與埠號不變；H3 若經 `:8082` 使用 `fast`，現在帶思考預算的請求不再 400。本輪未改 H3 任何程式或資料。