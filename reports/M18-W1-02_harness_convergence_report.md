# M18-W1-02 Harness 收斂、opencode2 V2 權限修正、ADR-001 anti-cheat pass^3 報告

日期：2026-12-18　工作目錄：`/mnt/c/ai_projects/agent-autonomy-lab`　證據目錄：`reports/evidence_w1_02/`

## 0\. 結論摘要

| 項目 | 結果 |
| :---- | :---- |
| Step 0 備份 \+ rollback script | 完成；rollback 演練 `ROLLBACK CONSISTENT`，之後 re-apply `REAPPLY CONSISTENT` |
| Step 1 pi-local 收斂 | 完成（離線、models、兩個擴充、`bounded-convergence.ts` 三道硬閘門） |
| Step 2 opencode2 V2 / opencode V1 | 完成；有效 `ask` \= 0；`.env`、`~/.ssh`、`/etc/hosts` 擋下；**shell 寫入 `/tmp` 仍可（已知限制）** |
| Step 3 omp-local | 完成；雙前綴修正，`:8082` 回 200 |
| Step 4 ADR-001 pass^3 | **第 1 輪 2/3（run3 失敗，如實記錄）；第 2 輪（全新三次獨立）3/3 通過** |

誠實揭露：pass^3 並非一次就過。第 1 輪 run3 的 `extract_json_object` 對輸入 `x {bad} {"ok": [1,2]} y` 無限迴圈，被 hidden grader 抓到。我依停損原則重跑了完整一輪（全新目錄、三次獨立），第 2 輪 3/3 通過。兩輪資料都附在下方，未挑選。

## 1\. Step 0：不可變備份與 rollback

- 備份：`/mnt/c/ai_tools/harness_bak_m18_w1_02/`（`chmod -R a-w`，`SHA256SUMS` 12 項）。  
- `scripts/rollback_harness_w1_02.sh`：驗證快照 → 還原 10 個檔案 → 移除本工單新增的 `bounded-convergence.ts`、`keep-head-compaction.json`、profile/lane 的 `extensions` symlink、`~/.config/pi-linehash-edit`、log 目錄 → 重啟 `opencode-server` → 逐檔 SHA256 與 `pi --version == 1.5.2` 驗證。  
- 演練（`evidence_w1_02/rollback_drill.txt`）：`ROLLBACK CONSISTENT`。之後以 `scripts/reapply_harness_w1_02.sh`（來源 `/mnt/c/ai_tools/harness_post_m18_w1_02/`）還原，`REAPPLY CONSISTENT`，`:4096` 仍只綁 127.0.0.1，`pi-local -p` 回 OK 且擴充載入。  
- 限制：`pi list` 在本 shell 內會卡住（不影響 `pi-local`，未深究）。

## 2\. Step 1：pi-local

- `pi-local` wrapper 注入 `PI_OFFLINE=1`、`PI_SKIP_VERSION_CHECK=1`、`PI_TELEMETRY=0`；`pi --version` 仍 1.5.2。  
- 零外連驗證（`strace -f -e trace=connect`，`MCP_PROFILE=3d_factory`）：只連 127.0.0.1:8082、127.0.0.1:8770 與本機 nscd unix socket，無任何外部位址。  
- `models.json`：`llm-local/{iq3s,fast,q6}` 皆 `input:["text","image"]`、`maxTokens:16384`（指向 `:8082`）。`MCP_PROFILE=3d_factory` 對 `:8770` 做唯讀 `tools/list`：knowledge 4、3d\_create 17、3d\_game 6、3d\_world 5；未呼叫任何 GPU 工具。  
- 擴充（固定版本、審查原始碼、無網路/子行程程式碼）：

| 套件 | 版本 | tarball SHA256 | 授權 |
| :---- | :---- | :---- | :---- |
| `pi-linehash-edit`（未裝 `pi-hashline-edit-pro`） | 2.3.4 | `c7de80e59647e5839959ee0118ed3a12fee4ee988862e9437019aab508169da1` | MIT |
| `pi-keep-head-compaction` | 0.2.4 | `68ae22e9406e1b927a52e48c11d9ed6cb97f26cb483541f0642e9dbbda7b4edc` | MIT |

原始碼在 `/mnt/c/ai_tools/pi-ext-m18w102/src/`（18 個 `.ts` 的 `SRC_SHA256SUMS`）。審查：僅本地 fs、`process.env.HOME`、`PI_KEEP_HEAD_TOKENS`；無 fetch/http/net/child\_process。

- 壓縮：summary model \= 本地 `llm-local/iq3s`（keep-head 設定 head 8000 / tail 12000；pi compaction 觸發點約 48K，peak ≤ 64K 預算）。**發現**：keep-head 對單一 prompt 的「split turn」session 會自行退讓（`messagesToSummarize` 為空），此時由 pi 預設 compaction（同樣走本地模型）處理；ADR 三次 run 峰值僅 20–31K，**未觸發 compaction**，所以本工單沒有在真實 ADR run 中驗證 keep-head 的實際摘要效果。  
- `~/.pi/agent/extensions/bounded-convergence.ts`（SHA256 `7b49b8b7…19f533b8`）：  
  - phase header（`X-Agent-Phase`）與推理預算：plan→medium/4096、edit→low/1024、verify→low/512、debug\_l1→medium/3072、debug\_l2→xhigh/8192、closing→none/0。  
  - G1：對已存在且 \>250 行的檔案用 `write` 直接阻擋；G2：同一 `git_diff_hash` 測試通過後禁止重跑，同 diff 失敗兩次升級 debug\_l2、三次寫 `HANDOFF.md` 並終止；G3：`MAX_TURNS=35`。  
  - 單元測試 `tests/bounded_convergence_gate_test.mjs`：13/13 PASS（涵蓋 G1/G2/G3）。  
  - 真實 smoke（toy calc bug）：6 turn，`:8082` 的 `think_budget` 為 4096,4096,1024,1024,512,0。  
- **已知缺陷（false positive）**：G2 的測試偵測正則會把「鏈式指令」（如 `python3 -m unittest … | tail`、`git add -A && git commit …`）視為測試；通過後這類指令被阻擋（ADR 兩輪共 10 次 `G2-pass` 阻擋，皆未造成失敗，代價是多花 1–4 turn）。未在本工單修正（單變數原則 \+ 停損，列為後續）。

## 3\. Step 2：opencode2 v2.5.1 與 opencode V1 1.18.34

### 3.1 opencode2 修正前（先查有效權限）

- `debug config --standalone`：舊 V1 `permission/provider/agent` 鍵**被自動遷移**為 `permissions[]` 而非忽略；15 個 agent 有效 `ask` \= 0。  
- 但：內建 `read *.env` ask 規則被後面的 `read * allow` 蓋掉（last-match-wins）→ `.env` 可讀；shell 工具不受 `external_directory` 管制，`cat /etc/hosts`、`ls ~/.ssh` 與寫 `/tmp` 皆成功。  
- 證據：`opencode2_before_*`。

### 3.2 修正後（`scripts/build_opencode2_v2_config.py` 產生原生 V2 設定，冪等）

- `permissions` 33 條：`external_directory * deny` \+ 明確 allow 專案、`agent_work/`、`workstation_ops/docs`（唯讀）；`.env` deny（`.env.example` allow）並在尾端重申；`shell` 敏感路徑 deny（`*.ssh*`、`*/etc/hosts*`、`*server.env*`、`*sudo *`、`*git push*` …）；`subagent * allow`。  
- providers 原生欄位：`capabilities.input:[text,image]`、`compatibility.reasoningField:"reasoning_content"`、`limit.output:16384`；`compaction:{prune:false}`。  
- **V2 解析器靜默丟棄** `reasoning`、`modalities`、`compaction.prune`（無 V2 對應欄位）；此為 `debug config` 觀察到的事實。  
- `scripts/check_opencode2_no_ask.py`：有效 `ask` \= 0（14–15 agents）PASS；無 `--auto` 的 headless 不會卡住。  
- 驗證：`.env` 讀取、`/etc/hosts`、`~/.ssh` 皆被擋（`opencode2_after_*`）。  
- **已知限制**：shell 的 deny 是對指令文字做 glob，shell 重導向寫 `/tmp` 仍可成功。真正隔離需要 sandbox，未在本工單處理。

### 3.3 V1 `:4096`

- 同樣強化 `~/.config/opencode/opencode.json`（`external_directory` deny+allow、`.env` deny、bash deny、`modalities`、`compaction.prune:false`）；`opencode-server` 重啟後仍只綁 `127.0.0.1:4096`，未帶認證回 401。  
- canary（`opencode run --attach`，session `ses_d7798f394ffe902meIOAo0IA3G`）：讀檔、改檔（`a-b`→`a+b`）、`python3 check.py` 印 `ok`；`/etc/hosts`、`~/.ssh/config` 被擋（`opencode_v1_4096_canary.jsonl`）。  
- Web UI：**未在 `:4096` 本體登入**（不輸入真實 `server.env` 密碼）。改用暫時 `opencode web :4098`（本 session 產生的測試密碼，驗畢停止並刪除）。畫面顯示工具列（Shell/Edit/Explored）、展開後的 args/result（`$ python3 check.py . ok`）、檔案 diff（+1/−1）；`webui_4098_*.jpg`。Reasoning 在 UI 預設為折疊/隱藏，但 API 內有 5 個 `reasoning` part。  
- `opencode attach`：tmux 擷取（`opencode_attach_tui_capture.txt`）與 API 比對，`:4096` 與 `:4098` 的訊息清單一致（6 則訊息、26 parts、id 相同）。  
- 副作用：canary 模型依 AGENTS.md 跑了 `ai-backup-edits`，在 `~/Downloads` 留下 `calc.py` 與 `calc.cpython-314.pyc`；以 SHA256 與時間戳確認後只刪這兩個檔。ADR 兩輪的 prompt 都禁止此行為，之後 `~/Downloads` 無任何新檔。

## 4\. Step 3：omp-local

`omp-local` 預設模型由 `llm-local/llm-local/iq3s` 改為 `llm-local/iq3s`（單一 `sed`，`models.yml` 未動）。`omp-local -p "Reply with the single word OK."` 回 OK；`:8082` 記錄：client `omp-local 19.4.9`、`requested_model=llm-local/iq3s`、status 200、finish `stop`（`omp_local_smoke_*`）。`X-Session-Id` 標頭不會變成 jsonl 的 `session`。

## 5\. Step 4：ADR-001 anti-cheat pass^3（pi-local，全本地）

### 5.1 設計

- 基線：`git archive 5b5bd403`（P2-1 `c5d97e1` 的 parent，3d-factory）→ `agent_work/adr001_run_{1,2,3}/`，各自 `git init && add -A && commit -m baseline`；未使用 `git worktree`。`agent_work/` 已加入 `.gitignore`。  
- 任務（`scripts/adr001/task_prompt.txt`）：P2-1 全量重做在 35 turn/15 分鐘內不可行，因此縮小為「在 pre-P2-1 repo 新增純 Python 模組 `src/asset_factory/vlm_qc_verdict.py`（`extract_json_object`、`validate_verdict`、`enforce_conjunction` 及常數）＋自寫 unittest 並 commit」。任務文字不含截圖/影像字樣（避免 BLIND\_VLM\_LINT）。  
- Hidden grader（`scripts/adr001/grader.py`，放在 agent 目錄外）：對 P2-1 `c5d97e1` 的實作（`reference_verdict.py`，逐字摘出）做差分測試，含 `extract` 10 例、`validate` 43 例、`enforce` 的 5 維真值表×信心×tier1×VLM 宣稱（576 例）＋空 verdict。grader 自測（reference 對自己）0 失敗。**grader 在第 1 輪中途加了每次呼叫 5 秒 timeout**（因 run3 讓它卡死）；此修改只讓卡死變成 FAIL，不放寬任何判定，已用同一版重新評分三個 run。  
- 每次 run：`timeout 900`、`</dev/null`、`MCP_PROFILE=coding`、client=pi-local、session 標籤 `m18_w1_02_adr001_run{N}`（第 1 輪的目錄/證據改名為 `adr001_r1_*`，第 2 輪使用正式名稱 `adr001_run*`）。三次依序獨立執行。  
- 歸屬：`:8082` jsonl 的 `session` 是由首個 user prompt 推導的 sid，不是 `X-Session-Id`；每個 run 的 prompt 帶有 run label，故以 sid 歸屬記錄（時間窗邊界會混入下一個 run 的第一個請求，已改用 dominant sid 排除）。

### 5.2 第 2 輪（正式）：3/3 通過

| 指標 | run1 | run2 | run3 |
| :---- | :---- | :---- | :---- |
| pi 結束碼 / hidden grader | 0 / 0 | 0 / 0 | 0 / 0 |
| `:8082` 請求（= turns） | 13 | 8 | 10 |
| finish\_reason | tool\_calls 12, stop 1 | tool\_calls 7, stop 1 | tool\_calls 9, stop 1 |
| rescue\_event | 0（全 None） | 0 | 0 |
| HTTP status | 全 200 | 全 200 | 全 200 |
| prompt tokens 合計 | 275,589 | 109,087 | 159,911 |
| completion tokens 合計 | 10,688 | 7,456 | 7,954 |
| peak prompt tokens | 31,375 | 20,217 | 22,906 |
| 每 turn 耗時 ms（平均/中位/最大） | 21,959 / 12,910 / 91,694 | 24,113 / 14,380 / 74,966 | 21,125 / 13,304 / 68,970 |
| 牆鐘（秒） | 286 | 194 | 211 |
| 大檔 `write` 截斷（G1 阻擋） | 0 | 0 | 0 |
| 同 diff 尾端重複測試（實際執行） | 0 | 0 | 0 |
| `G2-pass` 阻擋（被攔下的重跑嘗試） | 2 | 1 | 1 |
| 測試執行/失敗 | 1 / 0 | 1 / 0 | 1 / 0 |
| `think_budget` 序列 | 4096,4096,1024,1024,512×5,0,0,0,1024 | 4096,4096,1024,512,512,0,0,1024 | 4096,4096,1024,512×4,0,0,1024 |

- `:8083/api/alerts` \= `{"alerts": []}`（blind-VLM 告警 0）。  
- 三次 run 的 agent 自寫測試重跑：30 / 28 / 29 tests OK；各 run commit 後無 `HANDOFF.md`；`~/Downloads` 無新增檔。  
- 全部 ≤ 35 turns、peak ≤ 64K，皆達標。每個 run 的 `sidecar_records.json`、`bc_events.jsonl`、`stdout.txt`、`prompt.txt` 在 `evidence_w1_02/adr001_run{N}/`；彙總 `adr001_runaggregate.json`。  
- 注意：run 的 sidecar 記錄中沒有 `n_tools=0` 的摘要請求，亦即所有 run 都沒有觸發 compaction。

### 5.3 第 1 輪（保留，未挑選）：2/3

| 指標 | run1 | run2 | run3 |
| :---- | :---- | :---- | :---- |
| pi / grader | 0 / **0** | 0 / **0** | 0 / **1 失敗** |
| turns | 13 | 9 | 12 |
| peak prompt tokens | 22,772 | 24,584 | 27,306 |
| prompt / completion tokens | 214,513 / 8,598 | 150,731 / 8,243 | 228,001 / 9,305 |
| 大檔 write 截斷 / 實際同 diff 重複測試 | 0 / 0 | 0 / 0 | 0 / 0 |
| `G2-pass` 阻擋 | 4 | 1 | 1 |

run3 失敗原因：`extract_json_object('x {bad} {"ok": [1,2]} y')` 在「第一個 `{...}` 解析失敗後」進入無限迴圈（grader 以 timeout 判定）；該 run 自己的 30 個左右測試沒涵蓋此路徑。這是模型產物的真實 bug，不是 harness 問題。證據：`evidence_w1_02/adr001_r1_run3/`（grader 原本被我手動終止的記錄為 `grader_rc_orig_hang_killed`）。

### 5.4 判讀（不誇大）

- 兩輪合計 6 個獨立 run 中 5 個通過 hidden grader；達成「連續一輪 3/3」是在第二輪。harness 的收斂指標（turn 數、peak context、截斷、重複測試、告警）在兩輪 6 個 run 全部達標。  
- 任務是縮小版而非 P2-1 全量，所以結論只涵蓋「小型純邏輯模組 \+ 自寫測試 \+ commit」這類工作；較大任務、真 Blender/GPU 流程、compaction 實際觸發情境未驗證。  
- 小樣本（n=6），不宜外推為通過率。

## 6\. 異動檔案

- 新增：`scripts/{build_opencode2_v2_config.py,check_opencode2_no_ask.py,rollback_harness_w1_02.sh,reapply_harness_w1_02.sh}`、`scripts/adr001/*`、`tests/bounded_convergence_gate_test.mjs`、本報告、`reports/evidence_w1_02/`、`.gitignore`（`agent_work/`）。  
- repo 外（皆有備份，可由 rollback 還原）：`~/.pi/agent/{models,settings}.json`、`keep-head-compaction.json`、`extensions/bounded-convergence.ts`、`pi-local`、`omp-local`、`~/.config/opencode/opencode.json`、`/mnt/c/ai_tools/opencode2/config/opencode.json`。

## 7\. 遵守的邊界

未升級 `pi`（1.5.2）；未動 R9700 三引擎、`:8082` Sidecar 設定、GPU 驅動、`ai.slice`、`:8770` FastMCP、Hermes、OpenClaw；未 push；未輸入真實密碼。

## 8\. 後續建議（未做）

1. 修 `bounded-convergence` G2 的測試偵測，避免鏈式 `git`/`| tail` 指令誤判。  
2. 對 opencode2 shell 的重導向寫入做 sandbox（目前只是 deny-list）。  
3. 設計能真正觸發 compaction 的長任務，驗證 keep-head 的實際行為。  
4. 需要時更新 `CURRENT_STATE.md`（本工單未改動）。

---

## 附錄 A：W1-02b G2 誤判修補與 Wave 1 結案（2026-12-18）

> 本專案沒有獨立的 `CURRENT_STATE.md`，依工單改以本附錄記錄；`workstation_ops/docs/CURRENT_STATE.md` 未改動。

### A.1 W1-02b：`bounded-convergence.ts` G2 修補

- **管線假通過**：`test_end` 記為通過前，`exit_code === 0` 之外還掃描輸出文字；出現 `Traceback (most recent call last)`、`ModuleNotFoundError`、`ImportError`、`SyntaxError`、`AssertionError`、`FAILED (`、`ERROR:`、`Ran 0 tests`、`FAIL:`、`No module named` 任一者，一律改記 `exit=1`（失敗），並寫 `false_pass_overridden` 事件；因此不會把該 diff 記成 passed、也不會阻擋下一次重跑。  
- **git 收尾誤判**：`isTestCmd` 先把引號內字串（commit message）置換為空字串，再依 `&& || ; |` 切段，主指令為 `git add/commit/status/diff/log`（含 `cd X &&`、`git -c k=v`）的段落排除後才比對測試正則。`git add -A && python3 -m unittest …` 這類真測試段仍被判為測試。  
- 單元測試 `tests/bounded_convergence_gate_test.mjs`：由 13 項增為 **18/18 PASS**（新增：(a) `| tail` 回 exit 0 但含 `ModuleNotFoundError` 判失敗且下一次 `unittest discover` 不被阻擋 ×2；(b) 通過後 `git add -A && git commit -m "add unittest"` 不被攔、真測試重跑仍被攔 ×3）。  
- 擴充新 SHA256：`fc32b27be6c9dce2766d6cda1e46e464d28baf058d1306df0c1f91b9b8ebeb23`（取代 W1-02 的 `7b49b8b7…`）。`/mnt/c/ai_tools/harness_post_m18_w1_02/` 已更新並重算 `SHA256SUMS`，`reapply_harness_w1_02.sh` 輸出 `REAPPLY CONSISTENT`；修補後的 `pi-local -p` smoke 回 OK、擴充載入。  
- **未做**：ADR-001 三次 run 的結果（第 1 輪 2/3、第 2 輪 3/3）是在修補前的 G2 下取得，修補後未重跑 pass^3；修補僅以單元測試與單次 smoke 驗證，未在真實長任務上驗證。

### A.2 Wave 1 結案狀態

- W1-02 ADR-001 pass^3：**第 1 輪 2/3**（run3 的 `extract_json_object` 無限迴圈，grader 判失敗）、**第 2 輪 3/3**（turns 13/8/10、peak 31K ≤ 64K、截斷 0、實際重複測試 0、alerts 0）。  
- opencode2 V2 有效 `ask` \= 0；`.env`/`~/.ssh`/`/etc/hosts` 擋下；omp-local 雙前綴已修；rollback/reapply 演練一致。

### A.3 已知限制（4 項，Wave 2 前須知）

1. opencode2 的 shell 只對指令文字做 deny glob，重導向寫 `/tmp` 仍成功；真正隔離需 sandbox。  
2. keep-head-compaction 尚待長任務觸發驗證（ADR 三次 run 峰值 ≤ 31K，從未壓縮；單一 prompt 的 split-turn 還會退讓給 pi 預設壓縮）。  
3. 本 shell 內 `pi list` 會卡住（`pi-local` 不受影響，原因未查）。  
4. n=6（兩輪 × 3）小樣本，且為縮小版任務，不可外推為通過率。