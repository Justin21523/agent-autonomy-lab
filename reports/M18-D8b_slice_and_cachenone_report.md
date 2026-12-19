# M18-D8b：iq3s 基準重校、8b-1 ComfyUI `--cache-none`、8b-2 `ai.slice 54G` 全鏈保護與 30 分鐘併發壓測

- 日期：2026-12-18（21:30–22:40 CST）  
- 執行者：Claude Code（agent-autonomy-lab）  
- 證據目錄：`reports/evidence_d8b/`  
- 狀態標記：8b-1 **verified（PASS）**；8b-2 設定與保護鏈 **verified**；30 分鐘併發壓測 **安全類門檻 PASS、iq3s 解碼門檻 FAIL（44.3 \< 45.27）**  
- 因為「8b-1 與 8b-2 全數達標」這個條件沒有成立，**沒有更新** `workstation_ops/docs/CURRENT_STATE.md`（見 §8）  
- **追加 8b-3（`CPUWeight`，§11）**：安全類門檻 PASS，iq3s 門檻仍然 **FAIL（42.7 \< 45.27）**，CURRENT\_STATE 仍然不更新  
- **追加 8b-4（`MemoryLow` 14G→32G＋固定暖機，§12）**：併發短探針 **46.0 ≥ 45.27 PASS**；但 iq3s 常駐 ≥32 GiB、PSI≈0、無併發高上下文 ≥50 三項 **FAIL**，CURRENT\_STATE 仍然不更新  
- **追加 8b-5（保留 `--cache-none`＋ComfyUI `MemoryHigh=9G`，§13）**：iq3s 卡頓 −86%、併發短探針 **47.7**（有 Blender 47.6）；代價是 H3 \+6.9%，桌面與 zram 指標沒有改善。依指示**暫不更新** CURRENT\_STATE，等定案  
- **追加 8b-6（ComfyUI `MemoryHigh` 9G→13G，§14）**：H3 回到 94.47 s（比 8b-5 快 5.1%），但 iq3s 卡頓 133 s、併發短探針 **44.1 \< 45.27 FAIL**；這輪起跑時桌面多占 3.4 GiB，是無法排除的干擾。三組裡只有 9G 通過 iq3s 門檻。依指示**暫不更新** CURRENT\_STATE  
- **定案（§15，2026-12-19）**：雙架構師拍板 ComfyUI `MemoryHigh=9G`，實機已改回 9G；保留 `--cache-none`、ai.slice 54G、MemoryLow 32G（5 層）、CPUWeight 1000／50。**D8b 結案**，CURRENT\_STATE 已同步更新

## 0\. 總表

| 項目 | 門檻 | 實測 | 判定 |
| :---- | :---- | :---- | :---- |
| iq3s S-Decode 新基準 `S_DECODE_BASELINE` | — | **50.3 tok/s**（49.6／50.3／50.8；wall 中位數 50.19） | 記帳 |
| 8b-1 H3 4 次 | 全 success、0 OOM | 4/4 success、0 OOM、0 Xid | ✅ |
| 8b-1 暖機中位數 | ≤ 97.97 s | **92.62 s**（D8a 88.33，+4.29 s／+4.9%） | ✅ |
| 8b-2 `memory.low` 全鏈 | 每層 ≥ 14 GiB | 5 層全部 15032385536（14 GiB） | ✅ |
| 壓測 `oom_kill` | \== 0 | ai.slice／iq3s／ComfyUI／mcp-gateway 全部 0 | ✅ |
| 壓測 `systemd-oomd` 擊殺 | \== 0 | 0 | ✅ |
| 壓測 iq3s 短探針 `predicted_per_second` 中位數 | ≥ 45.27（50.3 × 0.90） | **44.3**（n=17）；全部 34 次請求中位數 44.9 | ❌ 差 0.97 tok/s（−2.1%） |
| 32K–64K 長文 | 全數 200、不崩跌 | 17/17 HTTP 200（實際 prompt 36.2K–73.9K tokens），decode 38.5–50.3 | ✅ |
| iq3s `memory.events low` | 有跳動或如實註明 | **0**（未撞到回收邊界；峰值 `memory.current` 37.77 GiB） | 如實註明 |
| H3 每段生成 | 全 success | **18/18 success** | ✅ |
| Xid | 0 | 0 | ✅ |
| 桌面（KDE＋Brave） | 不卡死、不崩潰 | plasmashell 全程存活、Brave 程序數最低 32、系統 PSI some avg10 最高 10.39 | ✅ |
| Blender 併發（使用者補充） | 經 `:8770` 跑 Spoke B 工作 | **76 件** `submit_asset_job` 全在 `mcp-gateway`（ai.slice）內跑 Blender，連續約 25 分鐘 | 共存已驗證；「誰被犧牲」**未觸發**（見 §5.4） |

---

## 1\. 步驟 0：前置基線與健檢

### 1.1 iq3s S-Decode 新基準（任何異動前量測）

條件：`:8080` 直連、固定長輸出 prompt、`temperature=0`、`enable_thinking=false`、`max_tokens=1536`。腳本是 `scripts/d8b_sdecode_probe.py`，證據在 `step0_sdecode_baseline.json`。

| run | completion\_tokens | `predicted_per_second` | wall tok/s |
| :---- | :---- | :---- | :---- |
| 1 | 1536 | 49.6 | 46.78 |
| 2 | 1536 | 50.3 | 50.19 |
| 3 | 1536 | 50.8 | 50.69 |
| **中位數** |  | **50.3** | **50.19** |

**`S_DECODE_BASELINE = 50.3 tok/s`**，併發門檻 \= **45.27 tok/s**。

**與舊數字的差異記帳（D8b 前既有狀態）**：

- 舊文件的 52.9 tok/s 跟這次差 −2.6 tok/s（−4.9%）。量測條件不同：舊值的 prompt、輸出長度與是否經 sidecar 都沒有留下紀錄，所以只能記帳，不能歸因。  
- D8a 的「37.1」是 server decode。那次條件是 173 tokens 短輸出、`temperature=0.6`、經 `:8082`，跟這次不是同一種量法。這次 1536 tokens 長輸出、閒置狀態下沒有重現 37。  
- 37 附近的數字在這次只出現在**併發負載**下：壓測第 1 次短探針 37.0（剛重啟、H3 冷載入中），以及對照組（無 ai.slice）的 37.2 中位數（§5.3）。所以「\~37」是負載下的狀態，不是閒置基準。

### 1.2 cgroup v2 與 systemd-oomd

| 檢查 | 結果 |
| :---- | :---- |
| \`mount | grep cgroup2\` |
| `user@1000.service/cgroup.subtree_control` | `cpu memory pids`：memory 控制器已啟用 |
| `systemd-oomd` | active。全域預設是 pressure 60%／20s、swap 90% |
| `user@1000.service` 的 `ManagedOOMMemoryPressure` | 屬性是 `kill`、50%（來自 `/usr/lib/systemd/system/user@.service.d/10-oomd-user-service-defaults.conf`） |
| `oomctl` 實際監控 | **只列出 1 個 cgroup**（某個 konsole scope）。`user@1000.service` 和 ai.slice **都不在監控清單**（套用前後都一樣） |

證據：`step0_health.txt`、`step2_chain.txt`。

### 1.3 桌面常態記憶體（套用前，KDE＋Brave＋Claude app 開著）

- `free -h`：total 61 Gi、used 24 Gi、available 37 Gi；swap 用 7.0/15 Gi；zram 5.8G data → 1.7G compr。  
- `app.slice` 49.7 GiB，其中 AI 服務約 36.4 GiB（iq3s 29.5、ComfyUI 6.9）。**非 AI 的桌面＋app 約 13.3 GiB**，主要是 Brave 4.8、Claude app 4.6+0.6、Discord 0.5、Chromium 0.5，`memory.current` 也包含 page cache。另外 session.slice 0.5 GiB、system.slice 0.9 GiB。  
- **評估**：MemTotal 61.97 GiB − 54 GiB \= 7.97 GiB，**比現在桌面實際用量（約 13–15 GiB，含 page cache）少**。只要 ai.slice 真的長到 54G，桌面就會被迫回收 cache 或換到 zram。這次壓測 ai.slice 峰值只有 44.9 GiB，所以沒有發生；但 54G 對桌面來說**偏緊**，見 §7 建議 3。

### 1.4 備份與一鍵回滾

- 備份：`/mnt/c/ai_tools/d8b_slice_bak_20261218/`，共 23 檔＋`SHA256SUMS`。內容是 9 個相關 user unit 本體與其 `.d/` 目錄，以及 `system/pre_state.txt`，記錄套用前 3 個系統層 drop-in 目錄都不存在、`MemoryLow=0`。  
- 回滾腳本：`scripts/rollback_d8b.sh`，支援 `--dry-run`、`--only-8b2`。  
  - 套用前 dry-run：`step0_rollback_dryrun_pre.txt`（全部 skip absent）  
  - 套用後 dry-run：`step2_rollback_dryrun_post.txt`（列出 14 個檔案、3 個系統目錄、2 次 daemon-reload、4 個服務重啟）  
  - **實跑驗證**（§5.3 對照組需要）：`--only-8b2` 真的執行，結果見 `step3_rollback_only8b2_real.txt`。4 個服務全部 `active` 並回到 `app.slice`，3 層父鏈 `MemoryLow` 回到 0，`--cache-none` 保留。之後再重新套用 8b-2。

---

## 2\. 步驟 1（8b-1）：只加 `--cache-none`

- 變因：`~/.config/systemd/user/ai-comfyui.service.d/zz-d8b-cachenone.conf`。內容是 `ExecStart=` 清空，再寫入 unit 本體原 ExecStart 逐字＋ `--cache-none`。unit 本體沒有改。ComfyUI 0.47.1 的 `cli_args.py:142` 確認支援這個旗標。  
- 量測：`scripts/d8a_verify_h3_replay.py`（同 D8a 的 c78 reference graph），`--cold-restart --warm 3`。證據：`step1_cachenone_replay.{json,out}`。

|  | D8a 基準 | 8b-1（`--cache-none`） | 差異 |
| :---- | :---- | :---- | :---- |
| 冷啟動（重啟後第 1 次） | 91.75 s | **95.37 s** | \+3.62 s（+3.9%） |
| 暖 1／2／3 | — | 92.58／92.68／92.62 |  |
| **暖中位數** | 88.33 s | **92.62 s** | **\+4.29 s（+4.9%）** |
| status |  | 4/4 success |  |
| OOM／PTX／Traceback／Xid |  | 0／0／0／0 |  |
| ComfyUI `memory.peak` |  | 13,965 MiB |  |

判定：**PASS**（92.62 ≤ 97.97）。增幅 \+4.9% 是每次重新執行全部節點（不快取）的代價。重啟後 5.0 s 就 ready。

---

## 3\. 步驟 2（8b-2）：`ai.slice 54G`＋全鏈 `MemoryLow=14G`

### 3.1 slice 歸屬表

| 納入 `ai.slice` | 留在 `app.slice`（ai.slice 外） |
| :---- | :---- |
| `ai-llm-iq3s.service`（MemoryLow=14G） | KDE Plasma（session/app scopes） |
| `ai-llm-iq3s-max`／`ai-llm-q6`／`ai-llm-fast`／`ai-llm-fast-mx`／`ai-llm-cydonia`（R9700 其他 LLM profile，只加 `Slice=`；目前都 inactive） | Brave、Konsole、Claude app、Discord 等互動桌面 |
| `ai-comfyui.service` | `opencode-server`、`hermes-gateway`、`dsh-web` 等一般服務 |
| `ai-llm-sidecar.service`（只加 `Slice=`，沒有動程式或其他設定） |  |
| `mcp-gateway.service`（連同它派生的 3d-factory／Blender 子程序；只加 `Slice=`、`OOMScoreAdjust=300`，沒有動 `:8770` 程式） |  |

### 3.2 新增檔案（副本在 `evidence_d8b/units_applied/`）

- `~/.config/systemd/user/ai.slice`：`MemoryAccounting=yes`、`MemoryMax=54G`、`MemoryHigh=50G`、`MemoryLow=14G`  
- `ai-llm-iq3s.service.d/zz-d8b-slice.conf`：`Slice=ai.slice`、`MemoryLow=14G`、`OOMScoreAdjust=-200`、`ManagedOOMPreference=avoid`。檔名用 `zz-` 前綴，排序在 `memguard.conf`（OOMScoreAdjust=600）之後，才能蓋過它。  
- `ai-comfyui.service.d/zz-d8b-slice.conf`：`Slice=ai.slice`、`OOMScoreAdjust=500`  
- `ai-llm-sidecar.service.d/zz-d8b-slice.conf`、`mcp-gateway.service.d/zz-d8b-slice.conf`（後者加 `OOMScoreAdjust=300`）、其他 5 個 LLM profile 的 `zz-d8b-slice.conf`  
- 系統層（經 `asudo`）：`/etc/systemd/system/{user.slice.d,user-1000.slice.d,user@1000.service.d}/zz-d8b-memorylow.conf`，內容是 `MemoryLow=14G`

### 3.3 實測（`step2_chain.txt`）

| cgroup | memory.low | memory.high | memory.max |
| :---- | :---- | :---- | :---- |
| `user.slice` | 15032385536 | max | max |
| `user-1000.slice` | 15032385536 | max | max |
| `user@1000.service` | 15032385536 | max | max |
| `ai.slice` | 15032385536 | 53687091200（50G） | 57982058496（54G） |
| `ai-llm-iq3s.service` | 15032385536 | 40802189312（memguard 38G） | 50465865728（memguard 47G） |

`systemd-cgls --user-unit ai.slice`：iq3s（python wrapper＋strata-vision＋strata）、mcp-gateway、sidecar、ComfyUI 4 個服務都在裡面。

### 3.4 與工單規格不同之處（如實記錄）

1. **`ManagedOOMPreference=prefer` 不存在**。systemd 259 只接受 `none|avoid|omit`（`man systemd.resource-control`）。ComfyUI 沒有設這個屬性，改用 `OOMScoreAdjust=500` 讓它在 kernel OOM 時優先被選中。  
2. **`OOMScoreAdjust=-200` 沒有生效**。user manager（`user@1000`）本身的 oom\_score\_adj 是 100，非特權程序不能設得比這更低。systemd 把 EPERM 當成可忽略的錯誤，所以服務照常啟動，但 iq3s 三個程序的實際值都是 **100**。實際排序是 iq3s 100 \< sidecar 200 \< mcp-gateway 300 \< ComfyUI 500，**kernel OOM 時仍然會先選 ComfyUI**，方向符合工單意圖。  
3. **`ManagedOOMPreference=avoid` 目前沒有作用**。xattr `user.oomd_avoid=1` 已經寫入 iq3s 的 cgroup，cgroup 擁有者也是 justin，跟 `user@1000.service` 相同，符合 oomd 採用 xattr 的條件。但 `oomctl` 的監控清單裡沒有 `user@1000.service`，也沒有 ai.slice，所以 oomd 不會從 ai.slice 挑擊殺對象，avoid 只是預先設好。要讓它生效，需要另外在 ai.slice 設 `ManagedOOMMemoryPressure=kill`，這是新的變因，本工單沒有做（見 §7 建議 4）。  
4. 重新套用後的重啟有一個附帶成本：iq3s 重啟後第 1 次短探針只有 45.1 tok/s（expert cache 冷），之後 3 次閒置中位數 **49.5 tok/s**（相對基準 −1.6%，`step2_postslice_sdecode.json`）。

---

## 4\. 步驟 3：30 分鐘併發壓測

### 4.1 設定

- 腳本：`scripts/d8b_stress_30m.py`（每 10 s 採樣落盤 JSONL）、`scripts/d8b_blender_job.py`（經 `:8770/mcp/3d_create` 呼叫 `submit_asset_job`）  
- RTX 5080：H3 c78 graph 連續迴圈，每次換 seed，輸出到 `output/d8b_stress/`，結束後已刪除 36 個檔  
- R9700：短探針（同 §1.1 條件）與長文（目標 32K／48K／64K，實際 prompt **36.2K–73.9K** tokens，每次加不同 salt 避開 prompt cache）輪流送出  
- Blender：開始後 2 分鐘送第 1 件，之後連續迴圈到 22:15，共 **76 件**。輸入是 3 個既有的 `generated_raw.glb`（24–28 MB）：直接進 Blender retopo/bake（`cpu_fallback=True`）→ 匯出 → Tier-1 QC，`mock_vlm=True`（不占 R9700）。`artifacts_root` 設在隔離的 `agent_work/d8b_blender_artifacts/`，沒有寫進 3d-factory 正式資產庫或 RAG。跑完已刪除（3.0 GB）。  
- 時間：21:47:53–22:18:39（30.76 分鐘），184 筆採樣

### 4.2 結果

**H3（RTX 5080）**：18/18 success。exec\_s 中位數 **100.76 s**（97.78–107.27）。跟 8b-1 單獨跑的 92.62 s 相比慢 \+8.8%，這是跟 Blender／iq3s 搶 CPU 的併發成本。工單的壓測門檻只要求全部 success，所以這裡只記錄；H3 單獨回歸門檻（≤97.97）不適用於併發情境。

**iq3s（R9700）短探針**（`predicted_per_second`，n=17，全部 HTTP 200）：

`37.0, 46.5, 48.3, 42.4, 43.8, 43.7, 44.1, 45.2, 43.3, 45.6, 44.9, 43.2, 44.9, 44.3, 42.4, 44.5, 48.0` → **中位數 44.3**（wall tok/s 中位數 41.79）

**長文**（17/17 HTTP 200，沒有崩跌）：

| 目標 | n | 實際 prompt tokens | decode tok/s | prefill tok/s | wall s |
| :---- | :---- | :---- | :---- | :---- | :---- |
| 32K | 6 | 36,205–36,836 | 38.5–50.2 | 775–875 | 48.3–52.7 |
| 48K | 6 | 53,318–55,210 | 44.9–50.3 | 662–903 | 65.8–90.1 |
| 64K | 5 | 72,688–73,949 | 40.3–45.7 | 847–932 | 83.7–94.8 |

**記憶體與安全**（`stress/stats.txt`）：

| 指標 | 值 |
| :---- | :---- |
| ai.slice 峰值 `memory.current` | 44.92 GiB（沒碰到 50G high／54G max） |
| ai-llm-iq3s 峰值 | 37.77 GiB（含 `--mmap-experts` page cache） |
| ai-comfyui 峰值 | 13.13 GiB |
| mcp-gateway（含 Blender）峰值 | 3.28 GiB |
| app.slice 峰值 | 11.94 GiB |
| MemAvailable 最低 | 36.45 GiB |
| `memory.events`（ai.slice、iq3s、ComfyUI、gateway） | 壓測前後**完全一樣**；`max/oom/oom_kill` 全部 0 |
| oomd 擊殺／kernel OOM／Xid | 0／0／0 |
| zram | 3.1G→5.4G data（815M→1.7G compr） |
| 5080 VRAM 最高 | 13,673 MiB |

`memory.events` 的累計值（ai.slice `high=1583`、`low=17`）在壓測**開始前**就已經存在。`high=1583` 跟 iq3s 自己的 `high=1583` 完全相同，來源是 iq3s 重啟載入時碰到它自己的 memguard `MemoryHigh=38G`，不是 ai.slice 的 50G。`low=17` 來自 ComfyUI 重啟期間。壓測 30 分鐘內這些計數沒有增加。

### 4.3 時間序列摘要（每 5 分鐘）

| 分鐘 | ai.slice 峰值 GiB | iq3s 峰值 | ComfyUI 峰值 | mcp-gateway 峰值 | MemAvailable 最低 | 系統 PSI some avg10 最高 | 5080 VRAM 最高 MiB |
| :---- | :---- | :---- | :---- | :---- | :---- | :---- | :---- |
| 0–5 | 44.9 | 37.8 | 12.4 | 1.6 | 37.3 | 4.89 | 13609 |
| 5–10 | 44.8 | 33.1 | 10.8 | 2.0 | 36.6 | 2.75 | 13641 |
| 10–15 | 44.7 | 33.1 | 10.1 | 2.7 | 36.6 | 3.23 | 13673 |
| 15–20 | 44.7 | 33.0 | 9.7 | 3.2 | 36.6 | 10.39 | 13513 |
| 20–25 | 43.3 | 33.1 | 13.1 | 3.3 | 36.5 | 3.16 | 13513 |
| 25–30 | 41.8 | 31.5 | 9.4 | 2.3 | 36.5 | 2.51 | 13673 |
| 30–31 | 40.9 | 31.4 | 8.0 | 1.4 | 37.1 | 0.00 | 13513 |

---

## 5\. 分析

### 5.1 iq3s 掉速主要跟 Blender 的 CPU 負載同時出現

- 壓測中、Blender 迴圈連續執行期間（21:51:39–22:15:19）：短探針 13 次，**中位數 44.3**（42.4–45.6）  
- 沒有 Blender 迴圈時：46.5（只有第 1 件 Blender 短暫重疊）、48.3、48.0（迴圈結束後），**都 ≥ 45.27**  
- 第 1 次 37.0：iq3s 剛重啟、H3 冷載入，兩邊都在冷狀態  
- 這段期間 load average 約 21（32 threads），strata 的 `--pool-workers 15` 跟 Blender、ComfyUI 搶 CPU  
- 記憶體層面沒有壓力證據：ai.slice 離 50G high 還有 5 GiB、`memory.events` 沒有增加、MemAvailable ≥ 36 GiB、iq3s PSI some avg10 最高 3.87

### 5.2 iq3s `memory.events low = 0`

壓測沒有碰到回收邊界：整機 MemAvailable 一直 ≥ 36 GiB，ai.slice 也低於 high。所以**這次壓測沒有證明 MemoryLow 保護真的發揮作用**，只證明保護鏈的設定正確，每層實測值都是 14 GiB。iq3s 峰值 `memory.current` 是 37.77 GiB。

### 5.3 對照組：拿掉 8b-2、同條件 12 分鐘（`control_no_slice/`）

為了判斷掉速是不是 ai.slice 造成的，我用 `rollback_d8b.sh --only-8b2` 撤掉 8b-2（保留 `--cache-none`），跑同樣的 H3＋iq3s＋Blender 迴圈 12 分鐘，之後再重新套用 8b-2。

|  | 有 ai.slice（30 min） | 無 ai.slice（12 min 對照） |
| :---- | :---- | :---- |
| iq3s 短探針中位數 | **44.3**（n=17） | **37.2**（n=7；41.6／37.2／42.7／34.5／34.3／35.5／46.9） |
| iq3s 全部請求中位數 | 44.9 | 42.7 |
| H3 exec 中位數 | 100.76 s（n=18） | 94.11 s（n=8） |
| H3 success | 18/18 | 8/8 |
| Blender 件數 | 76 | 36 |
| iq3s 峰值 memory.current | 37.77 GiB | 29.98 GiB |
| MemAvailable 最低 | 36.45 GiB | 38.04 GiB |
| oomd／Xid | 0／0 | 0／0 |

**解讀（保守）**：

- 沒有 ai.slice 時，iq3s 在同樣負載下**不會比較快**，甚至更慢（37.2）。所以 ai.slice **不是** iq3s 沒達標的原因。  
- 但兩組都沒有記憶體壓力（MemAvailable ≥ 36 GiB、iq3s low=0），**不能把 44.3 對 37.2 的差異歸功於 MemoryLow**。對照組樣本小（n=7）、時間短、而且剛重啟（expert cache 比較冷），差異可能來自這些因素。  
- 工單提到的「\~37 tok/s」在「無 ai.slice＋併發」條件下重現了，所以它是**負載下**的數字，不是閒置基準。

### 5.4 Blender 併發情境：共存已驗證，誰被犧牲沒有觸發

- 76 件 `submit_asset_job` 全部經 `:8770` → `mcp-gateway` 的 stdio 子程序（3d-factory `.venv-mcp`）→ Blender headless 執行。`systemd-cgls` 確認子程序在 `ai.slice/mcp-gateway.service` 底下。  
- 每件 9.9–31.2 s，合計 1402.7 s Blender 時間。結果是 25 件 `PUBLISHED`、51 件 `FAILED @ TIER1_QC`。失敗原因**全部**是輸入網格本身的品質（non\_manifold\_edges、disconnected\_shells、micro\_fragments，固定發生在 crystal\_rock 和 birch\_tree 兩個輸入），**沒有任何一件是記憶體、OOM 或逾時**。  
- Blender、ComfyUI、iq3s 三者在同一個 54G 池裡共存 25 分鐘：0 oom\_kill、0 oomd、0 Xid。  
- **但三者合計峰值只有 44.9 GiB，沒有擠到 54G**，所以「撞線時先回收或犧牲 ComfyUI 而不是 iq3s」這件事**沒有被實際觸發**。目前只能確認設定上的順序：kernel OOM 分數 iq3s 100 \< gateway 300 \< ComfyUI 500、MemoryLow 只保護 iq3s。**「撞線時的犧牲順序」未驗證**。

---

## 6\. 回滾驗證摘要

| 動作 | 結果 | 證據 |
| :---- | :---- | :---- |
| 套用前 `--dry-run` | 14 項全部 skip absent，只計畫 daemon-reload 與 4 個重啟 | `step0_rollback_dryrun_pre.txt` |
| 套用後 `--dry-run` | 正確列出 11 個 user 檔、3 個 system 檔與空目錄、2 次 daemon-reload、4 個重啟 | `step2_rollback_dryrun_post.txt` |
| **實跑 `--only-8b2`** | 4 個服務 active 並回到 `app.slice`；3 層父鏈 `MemoryLow=0`；`--cache-none` 保留；`/etc` 三個 `.d` 目錄已移除 | `step3_rollback_only8b2_real.txt` |
| 重新套用 8b-2 | 5 層 `memory.low` 回到 14 GiB；4 個服務 active 且在 ai.slice | 本報告 §3.3 |

完整回滾（含 `--cache-none`）：`scripts/rollback_d8b.sh`（不加參數）。

---

## 7\. 參數調整建議（沒有放寬門檻）

1. **（建議下一個單一變因 8b-3）CPU 優先權**：iq3s 掉速跟 Blender 的 CPU 負載同時出現，而 `user@1000` 已啟用 `cpu` 控制器。建議只加一個變因：`ai-llm-iq3s` 設 `CPUWeight=1000`、`mcp-gateway` 設 `CPUWeight=50`（ComfyUI 維持預設 100），再用同一支 `d8b_stress_30m.py` 重跑 30 分鐘，看短探針中位數能不能 ≥ 45.27。另一個做法是用 `AllowedCPUs=` 隔離 strata 的 15 個 pool worker，但影響比較大，放在後面。  
2. **限制 Blender 執行緒數**（例如 `blender -t 8`）也會有效果，但這要改 3d-factory 程式，需要先核准。  
3. **54G 對桌面偏緊**：桌面常態用量約 13–15 GiB（含 page cache），61.97 − 54 \= 7.97 GiB。這次沒有撞線，所以沒有實際影響。如果之後真的出現 54G 滿載情境，建議改成 `MemoryMax=52G`／`MemoryHigh=48G`，或者保持 54G 但接受桌面 page cache 被回收、換進 zram。  
4. **oomd**：如果要讓 `ManagedOOMPreference=avoid` 真的生效，需要在 ai.slice 加 `ManagedOOMMemoryPressure=kill`（再加一個合理的 Limit，例如 70%）。這是新的擊殺機制，可能在 H3 長渲染時誤殺 ComfyUI，建議單獨開工單量測。  
5. **撞線驗證**：如果要證明「被犧牲的是 ComfyUI 而不是 iq3s」，需要一個刻意把 ai.slice 推到 50G 以上的測試，例如暫時把 ai.slice 降到 `MemoryHigh=40G`、或加一個 Blender 高面數 bake。這也要單獨開工單。

---

## 8\. CURRENT\_STATE 處理

工單規定只有在 **8b-1 與 8b-2 全數達標**時才更新 `workstation_ops/docs/CURRENT_STATE.md`。8b-2 壓測的 iq3s 門檻沒有過（44.3 \< 45.27），所以**本工單沒有修改 CURRENT\_STATE.md**。

要注意的是，CURRENT\_STATE「現行實機狀態」裡的「`ai.slice` 為 `MemoryMax=infinity`」與「ComfyUI 未帶 `--cache-none`」兩行，**現在已經跟實機不一致**：8b-1 與 8b-2 的設定都保留在實機上，因為兩項安全門檻都通過，而且對照組顯示 ai.slice 沒有讓 iq3s 變慢。是否要在 CURRENT\_STATE 加一行「已套用、未驗收」的註記，或者用 `rollback_d8b.sh` 回到 D8b 前狀態，交給 Justin 決定。

## 9\. H3 對接點

- ComfyUI 現在帶 `--cache-none`：H3 暖機單次 \+4.29 s（88.33 → 92.62 s），仍在 H3 回歸門檻 97.97 s 以內。H3 review loop 的每次 reroll 都會完整重跑所有節點，沒有快取命中的加速。  
- 併發時（iq3s 長文＋Blender 同時跑），H3 單次約 100.8 s（97.8–107.3），18/18 success。H3 長片批次如果跟 Spoke B 3D 工作排在同一時段，排程估算請用約 101 s／段。  
- ComfyUI 的 kernel OOM 分數是 500，是 ai.slice 裡最優先被 OOM 選中的程序。H3 渲染期間如果整個 AI 池撞到 54G，最先被砍的會是 H3 渲染本身，而不是 iq3s（這個順序目前只是設定，還沒實際觸發驗證，見 §5.4）。  
- H3 正式 review loop 仍然被 `SHADOW_ORIGIN` 擋住（D8a 既有限制），本工單繼續沿用等價 graph 重播量測，沒有改 H3 程式。

## 10\. 未觸碰項目確認

`memory.reclaim`、NVIDIA 驅動、Sidecar 程式與設定（只加 `Slice=` drop-in）、Harness、`:8770` FastMCP 程式（`gateway.py` 沒動，只加 `Slice=`／`OOMScoreAdjust=` drop-in）、`ai-comfyui.service` 本體、3d-factory 程式：**全部沒有修改**。

## 附帶影響：8b-1 重播重用了 D8a 腳本的輸出前綴，覆寫了 `comfyui/output/d8a_verify/h3_replay/` 下 4 個 `*_00001.safetensors` latent（D8a 的測試產物）。本工單結束時已經把自己產生的 8 個檔案刪除，所以那 4 個 D8a 的 latent 也不在了。它們不是保護資產；D8a 的 mp4 和 JSON 證據都還在。

## 11\. 附錄：M18-D8b-3（單一變因 `CPUWeight`）

- 日期：2026-12-18 22:45–23:25 CST  
- 證據：`reports/evidence_d8b/d8b3/`（`cpu_weight_check.txt`、`rollback_dryrun.txt`、`warmup_idle.json`、`stress/`、`stats.txt`、`probe_vs_psi.txt`）  
- 判定：**FAIL**（iq3s 短探針中位數 42.7 \< 45.27）。其他硬門檻都 PASS。**沒有更新 CURRENT\_STATE.md**。

### 11.1 變因與生效確認

只在既有的 `zz-d8b-slice.conf` 末尾追加一行，其他 8b-1／8b-2 設定都沒動：

| unit | 追加 | `systemctl show CPUWeight` | `/sys/fs/cgroup/.../cpu.weight` |
| :---- | :---- | :---- | :---- |
| `ai-llm-iq3s` | `CPUWeight=1000` | 1000 | **1000** |
| `ai-llm-iq3s-max`／`q6`／`fast`／`fast-mx`／`cydonia` | `CPUWeight=1000` | 1000（皆 inactive） | — |
| `mcp-gateway` | `CPUWeight=50` | 50 | **50** |
| `ai-comfyui` | 不變 | \[not set\] | 100 |
| `ai-llm-sidecar` | 不變 | \[not set\] | 100 |
| `ai.slice`／`app.slice` | 不變 | — | 100／100 |

- `daemon-reload` 後**即時生效**，服務沒有重啟（PID 和套用 8b-2 時相同），`systemd-cgls` 顯示的成員也一樣。  
- `rollback_d8b.sh --dry-run`：仍然列出 14 個 `rm -f`，其中 9 個是 `zz-d8b-slice.conf`。CPUWeight 寫在這些檔案裡，所以會跟著一起移除，回滾腳本不需要修改。

### 11.2 壓測條件（和 8b-2 相同）

- 同一套 `d8b_stress_30m.py` 參數，同樣在 \+120 s 送 1 件 Blender 工作。之後的 Blender 迴圈在 \+225 s 到 \+1620 s 之間執行（用同樣 3 個輸入輪流），跟 8b-2 的時程相同。  
- 壓測前 iq3s 做了 2 次閒置暖機：45.1（剛重啟、冷快取）、48.1。  
- 時間：22:49:21–23:20:47（31.44 分鐘）。Blender 共 81 件。ComfyUI 輸出 40 個檔、Blender 隔離產物 2.2 GB，都已刪除。  
- 背景常駐負載：`system.slice/h3-studio.service`（uvicorn）在三輪壓測期間都在跑（開機後累計約 36 分鐘 CPU time）。沒有動它，三輪條件一致。

### 11.3 結果（與 8b-2 並排）

| 指標 | 8b-2（無 CPUWeight） | 8b-3（CPUWeight） | 門檻 |
| :---- | :---- | :---- | :---- |
| iq3s 短探針 `predicted_per_second` 中位數 | 44.3（n=17） | **42.7**（n=16） | ≥ 45.27 ❌ |
| 短探針個別值 | 37.0–48.3 | 32.7／36.8／39.3／39.5／40.3／40.3／42.4／42.6／42.8／43.1／43.5／44.4／44.9／45.9／47.0／48.1 |  |
| 短探針 wall tok/s 中位數 | 41.79 | 40.71 |  |
| 長文（實際 35.6K–73.9K tokens） | 17/17 × 200，decode 中位數 45.7 | 16/16 × 200，decode 中位數 42.1（最低 15.1、25.8） | 全 200 ✅ |
| 長文 prefill 中位數 | 866 tok/s | 792 tok/s |  |
| H3 | 18/18 success，中位數 100.76 s | **20/20 success，中位數 92.50 s**（89.67–97.96） | 全 success ✅ |
| Blender 單件耗時中位數 | 19.05 s（76 件） | **17.70 s**（81 件，9.4–34.3） | 比對 |
| `oom_kill`（ai.slice／iq3s／ComfyUI／gateway） | 0 | 0 | ✅ |
| oomd 擊殺／kernel OOM／Xid | 0／0／0 | 0／0／0 | ✅ |
| 桌面 | plasmashell 存活、Brave ≥32 程序 | 同左 | ✅ |
| iq3s 常駐 `memory.current` | 約 32.7 GiB（峰值 37.77） | **約 28 GiB**（峰值 29.08） |  |
| iq3s memory PSI some avg10 最高 | 3.87（幾乎都是 0） | **33.47**（經常 5–33） |  |
| MemAvailable 最低 | 36.45 GiB | 38.65 GiB |  |

### 11.4 時間序列摘要（8b-3，每 5 分鐘）

| 分鐘 | ai.slice 峰值 | iq3s 峰值 | ComfyUI 峰值 | mcp-gateway 峰值 | app.slice 峰值 | iq3s mem PSI some 最高 | MemAvailable 最低 |
| :---- | :---- | :---- | :---- | :---- | :---- | :---- | :---- |
| 0–5 | 42.4 | 29.1 | 15.1 | 1.6 | 17.0 | 10.0 | 38.6 |
| 5–10 | 43.4 | 28.7 | 16.9 | 1.8 | 5.2 | 11.1 | 40.6 |
| 10–15 | 42.5 | 28.8 | 15.6 | 1.9 | 5.6 | 27.6 | 40.7 |
| 15–20 | 42.2 | 28.6 | 13.2 | 2.0 | 5.6 | 21.4 | 40.1 |
| 20–25 | 42.6 | 28.4 | 14.3 | 1.9 | 5.4 | 33.5 | 39.7 |
| 25–30 | 42.0 | 28.5 | 13.5 | 1.8 | 5.4 | 28.4 | 40.0 |
| 30–31 | 41.2 | 28.2 | 13.1 | 0.2 | 4.9 | 11.1 | 40.1 |

### 11.5 分析

1. **CPUWeight 有生效，但沒有幫到 iq3s**。壓測中段取樣：weight 只有 50 的 `mcp-gateway` 的 `cpu.pressure some` 只有約 1–2%，Blender 單件反而稍快（17.7 s 對 19.05 s）；而 weight 1000 的 iq3s，`cpu.pressure some` 仍然有 29–58%。這表示 iq3s 等的 CPU 大多不是被 Blender 搶走的。可能的來源有：strata 15 個 pool worker 加上自己的其他執行緒互相競爭（SMT）、ai.slice 以外的程序（例如 system.slice 的 h3-studio），或記憶體缺頁造成的連鎖等待。這些都還沒有逐一驗證。  
2. **這一輪的主要差異在記憶體，不在 CPU**。iq3s 的 `--mmap-experts` page cache 常駐量從約 32.7 GiB 降到約 28 GiB，memory PSI 從幾乎 0 升到經常 5–33%。expert 頁被全域回收後要重新讀回，decode 就會掉速。`probe_vs_psi.txt` 顯示：8b-3 期間 iq3s memory PSI \< 1 的請求，decode 中位數 **44.65**（n=8）；PSI ≥ 1 的只有 **41.4**（n=24）。8b-2 期間 34 次請求裡有 33 次 PSI \< 1。  
3. **為什麼兩輪常駐量不同**：兩輪壓測前 iq3s 都是在重新套用設定後重啟，但 8b-2 開始時 iq3s 已經有 32–38 GiB 常駐，8b-3 只有約 26–29 GiB。全域 MemFree 一直只有約 1 GiB（MemAvailable 約 40 GiB 都是 cache），kswapd 持續回收。iq3s 只有前 14 GiB 受 `MemoryLow` 保護，超出的部分可以被回收。造成起始常駐量差異的確切原因**無法從現有數據判定**。  
4. **因此 CPUWeight 的效果無法單獨評估**：兩輪之間 iq3s 記憶體狀態這個不受控變因的差異，明顯大於 CPUWeight 帶來的變化。H3 變快（100.76 → 92.50 s）也可能是同一個原因：iq3s 少占了 page cache，留給 ComfyUI 的 I/O 和 cache 比較多。只用這兩輪資料，不能說這是 CPUWeight 的效果。  
5. **`low` 事件確實有出現**：ai.slice `low` 計數從 17 升到 37（發生在 8b-3 前重啟到壓測之間），iq3s 自己的 `low=1`、mcp-gateway `low=8`。這表示保護邊界有被碰到，但壓測期間這些計數沒有再增加。

### 11.6 下一步建議（沒有放寬門檻）

依照工單，未達標時的下一步是改測 `mcp-gateway CPUQuota` 或 `AllowedCPUs`。但 §11.5 的數據顯示，目前最大的不受控變因是 **iq3s 的 expert page cache 常駐量**，而不是 Blender 搶 CPU。建議先處理記憶體，再考慮 CPU 隔離：

1. **（建議 8b-4，單一變因）提高 iq3s 的保護量**：把 `ai-llm-iq3s` 的 `MemoryLow` 從 14G 提到約 32G，讓它涵蓋 expert 工作集（8b-2 時無壓力狀態下常駐約 32.7 GiB）。**整條父鏈**（`user.slice`、`user-1000.slice`、`user@1000.service`、`ai.slice`）也要一起提到 ≥ 32G，否則子層的保護會被父層上限卡住。代價是：桌面在記憶體壓力下能回收的空間會變少，所以要搭配 §7 建議 3 一起看。  
2. 每輪壓測前，**用固定程序把 iq3s 的 expert cache 暖到相同常駐量**（例如重啟後跑固定的 3 次長文），並把起始 `memory.current` 記為控制變因，避免像這次一樣兩輪起始狀態不同。  
3. 記憶體保護穩定之後，如果 iq3s 的 `cpu.pressure` 仍然很高，再依工單原訂順序測 `mcp-gateway CPUQuota`，或用 `AllowedCPUs` 讓 strata 的 15 個 worker 獨占一組實體核心。

### 11.7 目前實機狀態

- 8b-1（`--cache-none`）、8b-2（ai.slice＋MemoryLow 鏈）、8b-3（CPUWeight）**三者目前都還套用在實機上**。8b-1 已 PASS；8b-2、8b-3 的安全類門檻都通過，但 iq3s 速度門檻都沒通過。要退回，執行 `scripts/rollback_d8b.sh`（全部回滾）或 `--only-8b2`（保留 `--cache-none`）即可。  
- `CURRENT_STATE.md` 沒有更新。

---

## 12\. 附錄：M18-D8b-4（單一變因：保護鏈 `MemoryLow` 14G → 32G＋固定暖機起點）

- 日期：2026-12-18 23:25 – 2026-12-19 00:20 CST  
- 證據：`reports/evidence_d8b/d8b4/`（`memorylow_check.txt`、`warmup.txt`、`stress/`、`stats.txt`、`highctx.json`、`rollback_dryrun.txt`），腳本新增 `scripts/d8b_highctx_probe.py`  
- 判定：**未全數達標**（見 §12.4）。依工單規定，**沒有更新 CURRENT\_STATE.md**。

### 12.1 變因與生效確認

只把既有 5 份 conf 的 `MemoryLow=14G` 改成 `32G`，並附一行註記。其他 8b-1／8b-2／8b-3 設定都沒動，iq3s 的 `memguard.conf`（`MemoryHigh=38G`）也照指示沒動。

| 層 | 檔案 | `/sys/fs/cgroup/.../memory.low` |
| :---- | :---- | :---- |
| `user.slice` | `/etc/systemd/system/user.slice.d/zz-d8b-memorylow.conf` | **34359738368** |
| `user-1000.slice` | `/etc/systemd/system/user-1000.slice.d/zz-d8b-memorylow.conf` | **34359738368** |
| `user@1000.service` | `/etc/systemd/system/user@1000.service.d/zz-d8b-memorylow.conf` | **34359738368** |
| `ai.slice` | `~/.config/systemd/user/ai.slice` | **34359738368** |
| `ai-llm-iq3s.service` | `ai-llm-iq3s.service.d/zz-d8b-slice.conf` | **34359738368** |

- `daemon-reload` 後即時生效，四個服務都沒有重啟（PID 不變）。  
- 回滾腳本 dry-run：仍然列出 14 個 `rm -f`，其中 3 個是系統層 memorylow conf，檔名沒變，所以腳本不用修改。

### 12.2 固定暖機起點（`warmup.txt`）

| 階段 | iq3s `memory.current` | memory PSI some avg10 | `memory.events low` | 說明 |
| :---- | :---- | :---- | :---- | :---- |
| 暖機前 | 25.73 GiB | 0.00 | 1 |  |
| 長文 37K | 27.66 | 0.75 | 174,214 | decode 32.8（冷） |
| 長文 55K | 28.35 | 0.59 | 174,247 | decode 48.5 |
| 長文 45K | 28.25 | 0.00 | 174,265 | decode 49.8 |
| 補暖機：長文 74K、55K、短探針 | 28.48 → 28.37 → 28.06 | 0.00 | 174,581 | decode 49.5／49.9／49.7；這期間 PSI 累計值**沒有增加** |
| **起點（計時開始）** | **28.06 GiB** | **0.00** | 174,581 |  |

**「起點常駐 ≥ 32 GiB」這個條件沒有達成。** 按照停損原則，我只補了一輪有上限的暖機（2 次長文＋1 次短探針）。iq3s 停在約 28 GiB，PSI 是 0，PSI 累計值也不再增加，解碼回到 49.5–49.9。這表示在這組 prompt 下，iq3s 暖機後的**實際工作集大約就是 28 GiB**；不是保護失效讓它長不上去。8b-2 時看到的 32.7–37.8 GiB，可能包含其他時期留下來、計在 iq3s 帳上的 page cache。這點無法從現有數據確認，只能記錄。

`low` 計數在第一次暖機時就跳到 17 萬：iq3s 當時低於 32G 保護線，只要被回收一次就記一筆。8b-2 時保護線只有 14G，iq3s 本來就在線之上，被回收不會記成 `low`。**所以 8b-4 和前幾輪的 `low` 數字不能直接比較。**

### 12.3 30 分鐘併發壓測結果（條件和 8b-2／8b-3 相同）

時間：2026-12-18 23:38:13 – 2026-12-19 00:09:55（31.7 分鐘）。Blender 共 82 件，其中 27 件 PUBLISHED，其餘都是輸入網格沒過 Tier-1 QC。ComfyUI 輸出 40 個檔、Blender 隔離產物 2.2 GB，都已刪除。

| 指標 | 8b-2 | 8b-3 | 8b-4 | 門檻 |
| :---- | :---- | :---- | :---- | :---- |
| iq3s 短探針中位數（全部） | 44.3（n=17） | 42.7（n=16） | **46.0**（n=17） | ≥ 45.27 ✅ |
| └ 和 Blender 迴圈重疊的探針 | 44.1（n=13） | 42.6（n=13） | **45.3**（n=12） |  |
| └ 沒和 Blender 重疊的探針 | 47.25（n=4） | 43.1（n=3） | **47.0**（n=5） |  |
| 長文 32K–64K（實際 35.6K–73.9K） | 17/17 × 200，中位數 45.7 | 16/16 × 200，中位數 42.1 | **17/17 × 200，中位數 47.1**（最低 16.1） | 全 200 ✅ |
| iq3s 常駐（最低／中位數／最高） | 27.1／32.65／37.77 | 25.1／28.15／29.08 | **25.9／27.84／28.28** | ≥ 32 GiB ❌ |
| iq3s memory PSI some avg10 最高 | 3.87 | 33.47 | **36.28** | ≈ 0 ❌ |
| └ PSI ≥ 5 的採樣數 | 0／184 | 50／188 | **44／189** |  |
| └ 壓測期間 PSI 累計卡頓時間 | 1.28 s | 84.8 s | **81.4 s** |  |
| PSI \< 1 的請求中位數／PSI ≥ 1 的請求中位數 | 44.9（33 次）／45.1（1 次） | 44.65（8）／41.4（24） | **46.45（16）／45.2（18）** |  |
| iq3s `high` 事件（memguard 38G） | 1583（壓測前就有，期間不變） | 0 | **0（期間沒有觸發）** | 記錄 |
| iq3s `low` 事件 | 0 | 1 | 174,581 → **3,553,496** | 記錄（見 §12.2 說明） |
| H3 | 18/18，中位數 100.76 s | 20/20，中位數 92.50 s | **20/20，中位數 93.17 s**（88.82–100.45） | 全 success ✅ |
| Blender 單件中位數 | 19.05 s | 17.70 s | **17.30 s** | 比對 |
| `oom_kill`／oomd／kernel OOM／Xid | 0 | 0 | **0／0／0／0** | ✅ |
| 桌面：plasmashell 存活／Brave 最少程序數 | ✅／32 | ✅／32 | **✅／30** | ✅ |
| app.slice 峰值 | 11.94 GiB | 17.03 GiB | **6.16 GiB** | 記錄 |
| 系統 PSI some／full 最高 | 10.39／10.26 | 11.3／7.96 | **10.45／6.81** | 記錄 |
| zram（data/compr，開始→結束） | 3.1G/0.8G → 5.4G/1.7G | 3.8G/1.1G → 7.3G/2.4G | **7.1G/2.5G → 7.0G/2.2G**（8G 幾乎滿） | 記錄 |
| SwapFree 最低 | 8.83 GiB | 5.04 GiB | **3.12 GiB** | 記錄 |

「桌面流暢」目前只能用 plasmashell 存活、Brave 程序數和系統 PSI 間接判斷，**沒有人實際操作桌面確認順暢度**。

#### 8b-4 時間序列摘要（每 5 分鐘）

| 分鐘 | ai.slice 峰值 | iq3s 最低/最高 | ComfyUI 峰值 | mcp-gateway 峰值 | app.slice 峰值 | iq3s mem PSI some 最高 | MemAvailable 最低 | SwapFree 最低 |
| :---- | :---- | :---- | :---- | :---- | :---- | :---- | :---- | :---- |
| 0–5 | 41.0 | 27.1/28.3 | 12.9 | 1.4 | 6.2 | 29.0 | 39.6 | 3.5 |
| 5–10 | 42.2 | 26.9/28.3 | 14.4 | 1.8 | 4.6 | 29.6 | 40.0 | 4.3 |
| 10–15 | 42.9 | 27.3/28.1 | 14.9 | 1.9 | 4.3 | 36.3 | 40.0 | 4.1 |
| 15–20 | 43.5 | 26.5/28.2 | 15.4 | 2.1 | 3.9 | 27.2 | 41.0 | 3.1 |
| 20–25 | 42.7 | 26.6/28.2 | 14.6 | 2.2 | 3.8 | 9.5 | 41.2 | 4.5 |
| 25–30 | 43.0 | 25.9/28.2 | 16.5 | 1.7 | 5.1 | 26.0 | 40.7 | 4.5 |
| 30–32 | 41.7 | 27.7/28.1 | 13.4 | 0.5 | 4.6 | 0.0 | 40.8 | 5.8 |

### 12.4 無併發高上下文核對（`highctx.json`）

壓測結束後，ComfyUI 佇列是空的、沒有 Blender 程序，才開始量。條件：`max_tokens=1024`、`temperature=0`、`enable_thinking=false`。我的 filler 估算偏多，實際 prompt 比目標大 13–15%。

| 目標 | 實際 prompt tokens | 輸出 | decode `predicted_per_second` | prefill tok/s | wall s | iq3s 常駐（前→後） | PSI avg10（後） |
| :---- | :---- | :---- | :---- | :---- | :---- | :---- | :---- |
| \~64K | 73,980 | 1024 | **49.8** | 1015 | 93.5 | 28.09 → 28.18 | 0.05 |
| \~128K | 148,939 | 1024 | **48.6** | 1026 | 166.3 | 28.18 → 28.31 | 0.01 |
| \~200K | 229,384 | 1024 | **46.0** | 1068 | 237.2 | 28.31 → 28.33 | 0.00 |

三筆都 **\< 50 tok/s ❌**。這段期間 iq3s 的 memory PSI 都接近 0，常駐也穩定，所以**這不是記憶體造成的**。decode 速度隨上下文變長而下降（74K 時 −1.0%、149K 時 −3.4%、229K 時 −8.5%，相對 50.3 基準），這是每產生一個 token 都要對越來越長的 KV cache 做 attention 的計算成本。換句話說，「\~200K 上下文仍 ≥ 50 tok/s」這個門檻，在目前的 strata／iq3s 引擎上，**任何記憶體或 CPU 排程設定都達不到**。是否修改這個門檻，由 Justin 決定，我沒有放寬。

### 12.5 門檻總表

| 門檻 | 結果 | 判定 |
| :---- | :---- | :---- |
| 併發 iq3s 短探針中位數 ≥ 45.27 | 46.0（有 Blender 45.3／沒有 Blender 47.0） | ✅ |
| 32K–64K 長文全 200 | 17/17 | ✅ |
| iq3s memory PSI ≈ 0，沒有 5–33% 的卡頓 | 最高 36.28，44/189 個採樣 ≥ 5 | ❌ |
| iq3s 常駐 ≥ 32 GiB | 中位數 27.84，最高 28.28 | ❌ |
| 無併發高上下文 ≥ 50 tok/s | 49.8／48.6／46.0 | ❌ |
| `oom_kill`／oomd／Xid \= 0 | 0／0／0 | ✅ |
| H3 全 success | 20/20 | ✅ |
| 桌面沒有崩潰 | plasmashell 存活、Brave ≥ 30 程序；順暢度沒有人工確認 | ✅（間接判斷） |

### 12.6 分析

1. **32G 保護沒有消除缺頁卡頓**。8b-4 整輪的記憶體卡頓累計 81.4 s，和 8b-3（沒有提高保護）的 84.8 s 幾乎一樣；iq3s 常駐也一樣是約 28 GiB。`low` 事件從 17 萬增加到 355 萬，代表 kernel 在 30 分鐘內持續突破 iq3s 的保護去回收它的頁面。  
2. **為什麼保護會被突破**：壓測中段取樣時，沒受保護、又能回收的 cache 只剩約 10 GiB（ComfyUI 9.2G、gateway 1.0G、app.slice 0.5G）；zram 7.2G／8G 幾乎滿了，SwapFree 最低只剩 3.1 GiB，匿名記憶體也很難再換出去。ComfyUI 每跑一段 H3 都要讀進約 25 GiB 的模型權重（MiniMaxH3 staged 約 20 GB＋VAE 約 5 GB），需要大量 page cache。`memory.low` 是「盡量保護」，可回收的不夠時，kernel 就會突破它（這時記一筆 `low` 事件）。**`MemoryLow` 只能決定誰先被回收，不能憑空多出記憶體**：iq3s 約 28G、ComfyUI 讀權重約 25G、桌面與其他約 10G，加起來已經超過 61.97 GiB 的實體記憶體。  
3. **短探針中位數過門檻（46.0），但不能證明是 32G 保護的功勞**。三輪的併發中位數 44.3／42.7／46.0 都落在 ±2 tok/s 範圍內；8b-4 的卡頓總量和 8b-3 一樣，可是同樣有卡頓時的請求速度比較好（PSI ≥ 1 時：8b-3 41.4、8b-4 45.2）。這個差距可能是正常的每輪變動。要確認 46.0 是穩定的，需要重複量測（例如同設定再跑 2 輪，看 pass^3）。  
4. **Blender 的 CPU 影響仍然存在，但比較小**：有 Blender 和沒有 Blender 的探針差 1.7 tok/s（45.3 對 47.0），約 3.6%。

### 12.7 下一步建議（沒有放寬門檻）

工單的分支條件是「PSI 已經歸零、但因為 Blender 卡在 44–48」才直接進 Plan B（`AllowedCPUs`）。這一輪 **PSI 沒有歸零**，所以不符合那個分支。建議依序：

1. **先降低整體記憶體需求，而不是繼續加保護**：記憶體卡頓的根源是 ComfyUI 每段讀約 25 GiB 權重，和 iq3s 的約 28 GiB 搶 page cache。可以考慮：  
   - 量測 ComfyUI 在 `--cache-none` 下，是否每段 H3 都重新從磁碟讀整份權重（單一變因：暫時拿掉 `--cache-none`，只看 iq3s PSI 是否下降）。如果是，`--cache-none` 對 iq3s 的副作用要列入取捨。  
   - 或者在排程上避免 H3 長批次和 iq3s 長上下文同時跑（`gpu-lease` 層級的取捨）。  
2. **swap／zram 已經接近滿**（zram 7G/8G，SwapFree 最低 3.1 GiB）：在 32G 保護下，桌面的匿名記憶體會優先被換進 zram。如果要長期保留 32G，建議另外評估 zram 大小（例如 16G）。這是系統層改動，需要另開工單。  
3. **Plan B（`AllowedCPUs` CCD0／CCD1 硬隔離）** 可以處理剩下約 3.6% 的 Blender CPU 影響，但不能解決記憶體卡頓。建議等記憶體問題處理後再做，或者明確把它當成「只解 CPU 部分」的單一變因。  
4. **高上下文 ≥ 50 tok/s 這個門檻需要 Justin 重新定義**：從數據看，上下文越長，decode 本來就越慢；建議改成依上下文長度分段的門檻（例如 ≤ 64K ≥ 48、\~128K ≥ 46、\~200K ≥ 44），或改用 server 端只算 decode 的指標。我沒有自行放寬門檻。

### 12.8 目前實機狀態

- 8b-1（`--cache-none`）、8b-2（ai.slice）、8b-3（CPUWeight）、8b-4（MemoryLow 32G）**全部都還套用在實機上**。  
- 32G 保護的副作用：桌面的 page cache 和匿名記憶體會優先被回收或換進 zram（SwapFree 最低 3.1 GiB）。如果覺得桌面變慢，可以執行 `scripts/rollback_d8b.sh` 全部回滾，或只把 5 份 conf 改回 `MemoryLow=14G`（再做 `daemon-reload`，不用重啟服務）。  
- `CURRENT_STATE.md` 沒有更新。

---

## 13\. 附錄：M18-D8b-5（單一變因：保留 `--cache-none`＋ComfyUI `MemoryHigh=9G`）

- 日期：2026-12-19 00:20–01:50 CST  
- 證據：`reports/evidence_d8b/d8b5/`（`comfy_anon_probe.txt`、`comfy_anon_series.json`、`warmup.txt`、`stress/`、`stats.txt`、`swap_by_unit.txt`、`rollback_dryrun.txt`）  
- 依使用者指示，本輪結束**不更新 CURRENT\_STATE.md**，等雙架構師看完 8b-4 vs 8b-5 一次定案。

### 13.0 先說明：中途撤回的 8b-5a（只當參考）

這一輪原本的變因是「拿掉 `--cache-none`」（8b-5a）。壓測跑到一半時，使用者改成本節的變因。8b-5a 當時只剩幾分鐘，所以讓它跑完，資料保存在 `evidence_d8b/d8b5a_no_cachenone_reference/`，**只當參考，不作為任何判定依據**。重點數字如下：

- 短探針中位數 **39.85**（有 Blender 40.8）  
- iq3s 卡頓累計 **99.5 s**、`low` 突破增加 509 萬次  
- H3 19/19 success，中位數 93.44 s  
- 0 oom\_kill／oomd／Xid

也就是說，**拿掉 `--cache-none` 沒有改善 iq3s，反而更差**。跑完後已把 `zz-d8b-cachenone.conf` 放回原位，並確認 ComfyUI 的 cmdline 有帶 `--cache-none`。

### 13.1 定值：實測 ComfyUI anon 峰值

`--cache-none` 放回後，跑 2 段 H3（93.58 s／92.61 s，都 success），每秒取樣 `ai-comfyui.service/memory.stat`：

| 項目 | 峰值 |
| :---- | :---- |
| `memory.current` | 15.01 GiB |
| **anon** | **4.75 GiB** |
| file（page cache） | 10.17 GiB |
| shmem／file\_mapped／kernel | 0.20／0.48／0.10 GiB |

`MemoryHigh` \= anon 峰值＋4G \= 4.75＋4 ≈ **9G**。**這比預期的「16G 左右」低很多**：ComfyUI 帳上大多是權重的 page cache，anon 只有不到 5 GiB。我照公式定為 9G。8b-4 壓測時 ComfyUI 的 `memory.current` 峰值 16.5 GiB，其中大部分也是 file。

### 13.2 變因與生效確認

- 只在 `ai-comfyui.service.d/zz-d8b-slice.conf` 追加 `MemoryHigh=9G`。`zz-` 前綴排序在 `memguard.conf`（40G）之後，所以會覆蓋它。  
- `zz-d8b-cachenone.conf`、8b-2／8b-3／8b-4 的其他設定都沒動：iq3s `memory.low`\=34359738368、iq3s `cpu.weight`\=1000、gateway 50、ai.slice `memory.max`\=54G。  
- `daemon-reload` 後，`ai-comfyui.service/memory.high` \= **9663676416**，服務沒有重啟。ComfyUI 從 13.4 GiB 被回收到 8 GiB，期間 `high` 事件 856 次。  
- 回滾腳本 dry-run 仍然列出 14 個 `rm -f`。`MemoryHigh=9G` 寫在 `zz-d8b-slice.conf` 裡，回滾時會一起被移除。

### 13.3 固定暖機起點（和 8b-4 同一程序：5 次長文＋1 次短探針）

起點：iq3s `memory.current` **27.75 GiB**、memory PSI some avg10 **0.00**，閒置短探針 **51.3 tok/s**。暖機期間 5 次長文 decode 是 50.2–51.2。和 8b-4 的起點（28.06 GiB、PSI 0）相當。

### 13.4 30 分鐘併發壓測結果

時間：01:14:22–01:45:02（30.68 分鐘），183 筆採樣。Blender 91 件（30 件 PUBLISHED，其餘都是輸入網格沒過 Tier-1 QC）。ComfyUI 輸出 36 個檔、Blender 隔離產物都已刪除。

| 指標 | 8b-4 | 8b-5a（參考） | 8b-5（MemoryHigh=9G） | 判讀 |
| :---- | :---- | :---- | :---- | :---- |
| **iq3s 記憶體卡頓累計** | 81.44 s | 99.48 s | **11.57 s（−86%）** | ✅ 明顯下降 |
| iq3s PSI ≥ 5 的採樣數 | 44／189 | 57／183 | **6／183**（都在開始後 10 分鐘內） | ✅ |
| iq3s PSI some avg10 最高 | 36.28 | 27.89 | 28.08（只在開始後 0–5 分鐘；10 分鐘後最高 1.3） |  |
| iq3s `low` 被突破次數（增量） | 3,378,915 | 5,094,431 | **278,402（−92%）** | ✅ |
| iq3s `high` 事件（memguard 38G） | 0 | 0 | **0** | 記錄 |
| iq3s 常駐（最低／中位數／最高） | 25.92／27.84／28.28 | 23.91／27.66／28.22 | **27.53／27.69／28.13**（波動最小） |  |
| **iq3s 短探針中位數** | 46.0 | 39.85 | **47.7**（n=19，47.1–49.5） | ✅ ≥ 45.27 |
| └ 有 Blender | 45.3（n=12） | 40.8 | **47.6**（n=14） | ✅ |
| └ 沒有 Blender | 47.0（n=5） | 34.6 | **48.8**（n=5） | ✅ |
| 短探針 wall tok/s 中位數 | 43.29 | 37.63 | **44.99** |  |
| 32K–64K 長文 | 17/17 × 200，中位數 47.1（最低 16.1） | 16/16 × 200，中位數 47.0 | **18/18 × 200，中位數 48.95（43.1–50.1）** | ✅ |
| 長文 prefill 中位數 | 837 tok/s | 828 | **890** |  |
| **H3** | 20/20，中位數 93.17 s（88.82–100.45） | 19/19，93.44 | **18/18，中位數 99.56 s（95.20–112.57）** | ⚠ 全 success，但 \+6.39 s（+6.9%） |
| Blender 單件中位數 | 17.3 s | 18.75 | **15.5 s** | 比較快 |
| ComfyUI `memory.current` 峰值 | 16.51 GiB | 16.11 | **9.00 GiB**（被鎖在 high） |  |
| ComfyUI `high` 事件（增量） | 0 | 0 | **535,598** | 回收確實鎖在 ComfyUI 內部 |
| ComfyUI 記憶體卡頓累計 | 5.77 s | 9.38 | **29.61 s** | 代價轉移到 ComfyUI |
| ai.slice 峰值 | 43.54 GiB | 44.02 | **40.07 GiB** |  |
| `oom_kill`／oomd／kernel OOM／Xid | 0 | 0 | **0／0／0／0** | ✅ |
| 桌面 app.slice（最低／中位數／最高） | 2.81／3.87／6.16 GiB | 2.43／3.83／8.10 | **4.51／5.08／5.96 GiB** | ❌ 沒回到 ≥ 10 GiB |
| app.slice 被換出的 swap（開始→最高→結束） | 2.86→6.54→4.80 GiB | 2.84→6.45→4.60 | **4.31→4.49→4.22 GiB**（壓測中沒再被換出） | ✅ 桌面沒被進一步擠壓 |
| ComfyUI 被換出的 swap（開始→最高→結束） | 4.67→4.81→2.84 | 0→4.08→3.94 | **1.38→4.59→2.50 GiB** | ComfyUI 自己的 anon 換進 zram |
| zram data（最高） | 7.0 G／8G | 7.0 G | **7.4 G／8G** | ❌ 仍然接近滿 |
| SwapFree（最低／結束） | 3.12／6.05 GiB | 4.08／4.91 | **4.79／7.18 GiB** | 部分改善 |
| `pswpin`／`pswpout`（30 分鐘增量，4 KiB pages） | 沒有記錄（8b-5 才新增） | 3.48M／5.35M（13.3／20.4 GiB） | **4.10M／6.46M（15.6／24.6 GiB）** | ⚠ 換頁量大，見 §13.6 |
| `pgmajfault`／`workingset_refault_file` | 沒有記錄 | 4.38M／163M | **1.91M／329M** |  |
| 系統 PSI some／full 最高 | 10.45／6.81 | 16.49／10.46 | **8.18／7.66** |  |
| plasmashell 存活／Brave 最少程序數 | ✅／30 | ✅／34 | **✅／34** | ✅（桌面順暢度沒有人工確認） |

#### 8b-5 時間序列摘要（每 5 分鐘）

| 分鐘 | ai.slice 峰值 | iq3s 最低/最高 | ComfyUI 峰值 | ComfyUI high 事件增量 | iq3s mem PSI 最高 | app.slice 峰值 | SwapFree 最低 | pswpout 增量 (GiB) |
| :---- | :---- | :---- | :---- | :---- | :---- | :---- | :---- | :---- |
| 0–5 | 39.8 | 27.6/28.0 | 9.0 | 59230 | 28.1 | 6.0 | 5.0 | 8.6 |
| 5–10 | 39.4 | 27.6/28.1 | 9.0 | 73332 | 6.2 | 5.7 | 4.8 | 5.1 |
| 10–15 | 40.1 | 27.6/28.1 | 9.0 | 76314 | 0.0 | 5.6 | 5.1 | 5.4 |
| 15–20 | 39.8 | 27.6/28.1 | 9.0 | 89005 | 0.0 | 5.9 | 5.1 | 3.4 |
| 20–25 | 39.6 | 27.5/28.1 | 9.0 | 107323 | 1.3 | 5.7 | 6.0 | 2.0 |
| 25–30 | 39.4 | 27.5/28.1 | 9.0 | 110123 | 0.0 | 5.9 | 6.8 | 0.1 |
| 30–31 | 38.5 | 27.6/27.6 | 9.0 | 7516 | 0.0 | 5.9 | 7.2 | 0.0 |

### 13.5 判讀（對照 8b-4）

| 判讀標準 | 結果 |
| :---- | :---- |
| iq3s 卡頓累計明顯低於 81.4 s | **11.6 s**（−86%） ✅ |
| iq3s `low` 被突破次數大幅下降 | **27.8 萬 vs 337.9 萬**（−92%） ✅ |
| 併發短探針中位數 ≥ 45.27（分列有無 Blender） | **47.7**（有 47.6／無 48.8） ✅ |
| 32K–64K 長文速度 | 18/18 × 200，中位數 48.95，最低 43.1（8b-4 最低 16.1） ✅ |
| 桌面 app.slice 回到 ≥ 10 GiB | **5.08 GiB（中位數）** ❌ |
| zram 不再衝到 7G/8G | **最高 7.4G** ❌ |
| SwapFree 明顯改善 | 最低 3.12 → **4.79**，結束 6.05 → **7.18 GiB** ⚠ 部分改善 |
| H3 全部 success、中位數沒有明顯拉長 | 18/18 success；**中位數 \+6.39 s（+6.9%），最長 112.57 s** ⚠ |
| `oom_kill`／oomd／Xid \= 0 | ✅ |

### 13.6 分析

1. **源頭找對了**：ComfyUI 每段 H3 讀進的約 25 GiB 權重 page cache，就是把 iq3s 擠出去的主因。把 ComfyUI 限制在 9G 後，回收主要發生在 ComfyUI 自己的 cgroup 裡（`high` 事件 53.6 萬次）。iq3s 的卡頓從 81 s 降到 12 s，短探針也變得很穩定（19 次都在 47.1–49.5）。兩輪起點條件相同（iq3s 都約 28 GiB、PSI 0），而且差距遠大於前幾輪之間的自然變動（±2 tok/s），**這次可以合理歸因到 `MemoryHigh=9G`**。  
2. **代價轉移到 H3**：ComfyUI 的卡頓從 5.8 s 增加到 29.6 s，`workingset_refault_file` 也翻倍（329M pages）。每段 H3 都要更頻繁地從磁碟重新讀權重，H3 中位數 \+6.9%，最長一段 112.57 s。H3 的 SLA 如果比 iq3s 重要，可以考慮把上限提高到 12–14G 再量一次（新的單一變因）。  
3. **換頁量很大，主要來自 ComfyUI 自己**：ComfyUI 在 9G 上限內，anon 4.75 GiB 跟 page cache 搶 4G 的空間，所以會把自己的 anon 換進 zram 再換回來（ComfyUI 的 swap 從 1.38 升到 4.59 GiB）。這些換頁集中在開始後 15 分鐘（8.6 → 0.1 GiB／5 分鐘），之後趨於穩定。**桌面的 swap 在壓測期間沒有增加**（app.slice 4.31 → 4.22 GiB），表示桌面沒有被進一步擠壓。  
4. **桌面 ≥ 10 GiB、zram 不滿這兩項沒有達成**：app.slice 約 5 GiB，是桌面目前實際常駐的量。另外約 4.3 GiB 是在前面幾輪就被換進 zram 的桌面記憶體，壓測期間沒有被換回來，因為沒人在用。zram 的 8G 是由桌面約 4.3G、ComfyUI 約 2.5–4.6G 和其他約 0.7G（iq3s）一起占滿的。這兩項要改善，需要的是 zram 加大，或 ComfyUI 的上限再調整，不是 `MemoryLow`。

### 13.7 給定案的建議（不更新 CURRENT\_STATE，等雙架構師拍板）

| 決策 | 建議 | 依據 |
| :---- | :---- | :---- |
| 保留 `--cache-none`？ | **保留** | 拿掉它的 8b-5a 讓 iq3s 更差（39.85、卡頓 99.5 s） |
| ComfyUI `MemoryHigh` | **9G**（iq3s 優先）；如果 H3 \+6.9% 不能接受，改 12–14G 再量一輪 | §13.6 第 1、2 點 |
| `MemoryLow` | **32G 可以保留，但效果有限**；真正有效的是限制 ComfyUI。如果想把桌面能回收的空間還回去，可以測一輪 14G＋ComfyUI 9G（單一變因） | §12.6、§13.6 |
| `ai.slice MemoryMax` | **54G 維持**；這輪峰值 40.07 GiB，還有 14 GiB 的餘裕 | §13.4 |
| `AllowedCPUs` | **目前不需要**；有 Blender 和沒有 Blender 只差 1.2 tok/s（47.6 對 48.8），都高於門檻 | §13.4 |
| zram | 建議另開工單評估加大到 16G（系統層） | §13.6 第 4 點 |
| 無併發高上下文 ≥ 50 tok/s | 這是引擎在長上下文下的計算成本（§12.4），需要重新定義門檻 | §12.4 |

### 13.8 目前實機狀態

- 生效中：8b-1 `--cache-none`、8b-2 ai.slice 54G、8b-3 CPUWeight 1000／50、8b-4 MemoryLow 32G（5 層）、**8b-5 ComfyUI MemoryHigh=9G**。  
- 回滾：`scripts/rollback_d8b.sh` 會全部移除。如果只想撤掉 8b-5，就刪掉 `ai-comfyui.service.d/zz-d8b-slice.conf` 最後三行，再做 `daemon-reload`，不用重啟服務。  
- 備註：這份報告每次 commit 後，都會被 `drive-git-sync` 從 Drive 拉回一份重新格式化的版本（跳脫 `<`／`_`、行尾加兩個空白）。我核對過 5ea997a 這次同步，只有格式變動，內容沒有改變。

---

## 14\. 附錄：M18-D8b-6（單一變因：ComfyUI `MemoryHigh` 9G → 13G）

- 日期：2026-12-19 11:45–12:40 CST  
- 證據：`reports/evidence_d8b/d8b6/`（`warmup.txt`、`stress/`、`stats.txt`、`rollback_dryrun.txt`）  
- 依雙架構師預先約定（「H3 明顯變慢就往上加 4G 重試一次」）執行。本輪結束**不更新 CURRENT\_STATE.md**，等雙架構師在 9G 和 13G 之間拍板。

### 14.1 變因與生效確認

- 只把 `ai-comfyui.service.d/zz-d8b-slice.conf` 的 `MemoryHigh=9G` 改成 `MemoryHigh=13G`，並加一行註記。  
- `daemon-reload` 後，`ai-comfyui.service/memory.high` \= **13958643712**（13 GiB），`systemctl show` 一致，服務沒有重啟。  
- 其他設定都沒動：ComfyUI cmdline 仍然帶 `--cache-none`、ai.slice `memory.max`\=54G、ai.slice 與 iq3s `memory.low`\=34359738368、iq3s `cpu.weight`\=1000、gateway 50。  
- 回滾腳本 dry-run 仍然列出 14 個 `rm -f`。

### 14.2 固定暖機起點（和 8b-4／8b-5 同一程序）

| 項目 | 8b-5 | 8b-6 |
| :---- | :---- | :---- |
| iq3s `memory.current`（起點） | 27.75 GiB | **27.75 GiB** |
| iq3s memory PSI some avg10 | 0.00 | **0.00** |
| 暖機 5 次長文 decode | 50.2–51.2 | 50.0–52.4 |
| 閒置短探針 | 51.3 | 49.3 |
| **桌面 app.slice（壓測第一筆採樣）** | **5.87 GiB** | **9.27 GiB** ⚠ |
| app.slice 已在 swap 裡的量 | 4.31 GiB | 2.28 GiB |
| SwapFree | 8.13 GiB | 9.30 GiB |

iq3s 的起點和 8b-5 完全相同。**不同的是桌面**：8b-5 在凌晨跑，這輪在中午跑，中間隔了約 10 小時，桌面在這段時間把約 2 GiB 從 swap 換回來，起跑時多占 **3.4 GiB**。這是工單的固定暖機程序沒有涵蓋到的條件，我無法在不碰使用者桌面的前提下把它還原，只能如實記錄。

### 14.3 30 分鐘併發壓測結果（三組並排）

時間：11:57:35–12:28:16（30.69 分鐘），183 筆採樣。Blender 75 件（25 件 PUBLISHED，其餘都是輸入網格沒過 Tier-1 QC）。ComfyUI 輸出 38 個檔、Blender 隔離產物 2.1 GB，都已刪除。背景排程（drive-git-sync、onedrive、各種 watcher）和前幾輪相同。

| 指標 | 8b-4（無 MemoryHigh） | 8b-5（9G） | 8b-6（13G） |
| :---- | :---- | :---- | :---- |
| **iq3s 記憶體卡頓累計** | 81.44 s | **11.57 s** | **133.32 s** ❌ |
| iq3s PSI ≥ 5 的採樣數 | 44／189 | 6／183 | **70／183**（每個 5 分鐘區段都有） |
| iq3s PSI some avg10 最高 | 36.28 | 28.08 | **38.12** |
| iq3s `low` 被突破次數（增量） | 3,378,915 | 278,402 | **5,066,658** |
| iq3s `high` 事件（memguard 38G） | 0 | 0 | 0 |
| iq3s 常駐（最低／中位數／最高） | 25.92／27.84／28.28 | 27.53／27.69／28.13 | **24.74／27.55／28.04** |
| **iq3s 短探針中位數**（門檻 45.27） | 46.0 ✅ | **47.7** ✅ | **44.1** ❌（n=17，34.7–47.2） |
| └ 有 Blender | 45.3（n=12） | 47.6（n=14） | **43.1**（n=13） |
| └ 沒有 Blender | 47.0（n=5） | 48.8（n=5） | **45.3**（n=4） |
| 短探針 wall tok/s 中位數 | 43.29 | 44.99 | 40.95 |
| 32K–64K 長文 | 17/17 × 200，中位數 47.1（最低 16.1） | 18/18 × 200，48.95（最低 43.1） | **16/16 × 200，45.4（最低 23.4）** |
| 長文 prefill 中位數 | 837 tok/s | 890 | 815 |
| **H3** | 20/20，中位數 **93.17 s**（88.82–100.45） | 18/18，**99.56 s**（95.20–112.57） | **19/19，94.47 s（90.39–103.42）** ✅ |
| └ 相對 8b-4／8b-5 | — | \+6.9%／— | **\+1.4%／−5.1%** |
| Blender 單件中位數 | 17.3 s（82 件） | 15.5 s（91 件） | 18.8 s（75 件） |
| ComfyUI `memory.current` 峰值 | 16.51 GiB | 9.00 | **13.00**（被鎖在 high） |
| ComfyUI `high` 事件（增量） | 0 | 535,598 | **105,019** |
| ComfyUI 記憶體卡頓累計 | 5.77 s | 29.61 s | **15.81 s** |
| ComfyUI swap（開始→最高→結束） | 4.67→4.81→2.84 GiB | 1.38→4.59→2.50 | **2.54→4.45→2.50** |
| `pswpin`／`pswpout`（30 分鐘增量） | 沒有記錄 | 15.6／24.6 GiB | **18.5／27.8 GiB** |
| `pgmajfault` | 沒有記錄 | 1.91M | **6.61M**（3.5 倍） |
| `workingset_refault_file` | 沒有記錄 | 329M | **181M** |
| ai.slice 峰值 | 43.54 GiB | 40.07 | **42.21** |
| 桌面 app.slice（最低／中位數／最高） | 2.81／3.87／6.16 GiB | 4.51／5.08／5.96 | **2.91／4.19／9.27** |
| app.slice swap（開始→最高→結束） | 2.86→6.54→4.80 GiB | 4.31→4.49→4.22 | **2.28→6.62→5.25**（壓測中被換出 4.3 GiB） |
| zram data（最高） | 7.0 G／8G | 7.4 G | **7.0 G** |
| SwapFree（最低／結束） | 3.12／6.05 GiB | 4.79／7.18 | **3.78／5.90** |
| 系統 PSI some／full 最高 | 10.45／6.81 | 8.18／7.66 | **11.77／9.02** |
| `oom_kill`／oomd／kernel OOM／Xid | 0 | 0 | **0／0／0／0** ✅ |
| plasmashell 存活／Brave 最少程序數 | ✅／30 | ✅／34 | **✅／27** |

#### 8b-6 時間序列摘要（每 5 分鐘）

| 分鐘 | ai.slice 峰值 | iq3s 最低/最高 | ComfyUI 峰值 | ComfyUI high 事件增量 | iq3s mem PSI 最高 | app.slice 峰值 | SwapFree 最低 | pswpout 增量 (GiB) |
| :---- | :---- | :---- | :---- | :---- | :---- | :---- | :---- | :---- |
| 0–5 | 42.1 | 26.9/27.8 | 13.0 | 3867 | 35.2 | 9.3 | 5.1 | 5.1 |
| 5–10 | 42.2 | 26.0/27.9 | 13.0 | 23572 | 30.8 | 5.6 | 3.8 | 6.7 |
| 10–15 | 41.3 | 24.7/28.0 | 13.0 | 12556 | 38.1 | 5.9 | 4.8 | 6.1 |
| 15–20 | 41.9 | 27.1/28.0 | 13.0 | 19956 | 28.4 | 5.2 | 4.0 | 2.7 |
| 20–25 | 42.0 | 26.3/28.0 | 13.0 | 19246 | 37.0 | 5.4 | 4.6 | 4.4 |
| 25–30 | 41.7 | 26.7/28.0 | 13.0 | 22995 | 30.5 | 5.0 | 4.5 | 1.5 |
| 30–31 | 40.5 | 27.3/27.6 | 12.8 | 853 | 0.0 | 4.8 | 5.1 | 0.3 |

和 8b-5 不同，iq3s 的卡頓**沒有在 10 分鐘後消失**，整整 30 分鐘每個區段 PSI 最高都在 28–38。

### 14.4 判讀

| 判讀標準 | 結果 |
| :---- | :---- |
| H3 中位數回到 8b-4 水準 | **94.47 s**（8b-4 \+1.4%、8b-5 −5.1%），最長 103.42 s ✅ |
| iq3s 卡頓維持在 8b-5 水準 | **133.3 s**，比 8b-4 還高 ❌ |
| 併發短探針中位數 ≥ 45.27（分列有無 Blender） | **44.1**（有 43.1／無 45.3） ❌ |
| 32K–64K 長文 | 16/16 × 200，中位數 45.4，最低 23.4 ⚠ |
| ComfyUI 自身換頁量下降 | `high` 事件 53.6 萬 → 10.5 萬、卡頓 29.6 → 15.8 s ✅；但系統 `pswpout` 反而 24.6 → 27.8 GiB |
| `oom_kill`／oomd／Xid \= 0 | ✅ |

### 14.5 分析

1. **13G 對 H3 有效**：ComfyUI 可以多保留 4G 權重 page cache，`high` 事件少了 80%、ComfyUI 卡頓減半，H3 中位數幾乎回到 8b-4（只差 \+1.4%）。  
     
2. **但 iq3s 退回到比 8b-4 還差**，而且不只是開頭：整整 30 分鐘都在卡。`pgmajfault` 是 8b-5 的 3.5 倍，對應 iq3s 用 `--mmap-experts` 讀的專家權重一直被回收、再從磁碟讀回來。`low` 突破 507 萬次，表示 kernel 找不到足夠的「沒受保護、可回收」的記憶體，只好回收 iq3s 32G 保護線以下的頁。  
     
3. **系統餘裕只差幾 GiB，這輪有兩個因素同時吃掉它**：  
     
   - (a) 本輪的變因：ComfyUI 多留 4G。  
   - (b) 無法控制的干擾：起跑時桌面多占 3.4 GiB，壓測中又被換出 4.3 GiB（8b-5 期間桌面 swap 沒有增加）。

   

   兩者加起來約 7 GiB，正好是 8b-5 時「iq3s 不會被碰到」的那段餘裕。**這輪只有一次執行，我沒辦法把 (a) 和 (b) 的影響拆開**，所以不能宣稱「13G 本身就會讓 iq3s 退回 44」。但可以確定的是：**在這台機器目前的記憶體餘裕下，ComfyUI 多 4G 加上桌面正常使用，就足以讓 iq3s 掉到門檻以下**。

   

4. **8b-4 為什麼比 8b-6 好**（ComfyUI 不設上限，峰值反而 16.5 GiB）：8b-4 期間桌面中位數只有 3.87 GiB（大部分被換出），8b-6 是 4.19 GiB，起跑更是 9.27 GiB。這也指向同一個結論：iq3s 的表現對系統整體剩下的幾 GiB 非常敏感，桌面使用量是其中一個不受控的變數。  
     
5. **兩種設定的取捨很清楚**：  
     
   - 9G：iq3s 穩（47.7），H3 \+6.9%。  
   - 13G：H3 回來（+1.4%），iq3s 在本輪條件下不過門檻（44.1）。

   

   **三組裡只有 9G 同時通過 iq3s 門檻和所有安全門檻。**

### 14.6 給定案的建議（不更新 CURRENT\_STATE，等雙架構師拍板）

| 決策 | 建議 | 依據 |
| :---- | :---- | :---- |
| ComfyUI `MemoryHigh` 9G 或 13G | **9G**（如果 iq3s 門檻 45.27 是硬性要求） | 只有 9G 通過；13G 在本輪 44.1 |
| 如果 H3 優先 | 13G 可以接受，但要同時接受 iq3s 併發時約 43–45 tok/s；或者先處理系統餘裕（下一列）再重測 | §14.5 第 3、5 點 |
| 要不要重跑 13G 來拆開桌面干擾 | 只有在打算選 13G 時才值得：重跑時讓桌面起點和 8b-5 一樣（app.slice 約 6 GiB）。選 9G 就不需要 | §14.5 第 3 點 |
| 擴大系統餘裕 | zram 8G → 16G（§13.7 已建議另開工單），可以讓桌面和 ComfyUI 的 anon 換頁不再直接壓到 iq3s | §14.5 第 2–4 點 |
| 其他（`--cache-none`、54G、MemoryLow 32G、CPUWeight） | 維持 §13.7 的建議 | §13.7 |

### 14.7 目前實機狀態

- 生效中：8b-1 `--cache-none`、8b-2 ai.slice 54G、8b-3 CPUWeight 1000／50、8b-4 MemoryLow 32G（5 層）、**8b-6 ComfyUI MemoryHigh=13G**。  
- 改回 9G：把 `ai-comfyui.service.d/zz-d8b-slice.conf` 的 `MemoryHigh=13G` 改回 `9G`，再做 `daemon-reload`，不用重啟服務。  
- 全部回滾：`scripts/rollback_d8b.sh`（dry-run 仍然列出 14 個 `rm -f`）。

---

## 15\. 定案紀錄（2026-12-19，D8b 結案）

雙架構師看完 8b-4／8b-5／8b-6 三組對照後拍板：**`MemoryHigh=9G`，不選 13G，不需重跑**。

### 15.1 定案設定（實機已套用並驗證）

| 項目 | 定案值 | 實機驗證 |
| :---- | :---- | :---- |
| ComfyUI `--cache-none`（8b-1） | 保留 | cmdline 帶 `--cache-none` |
| `ai.slice`（8b-2） | `MemoryMax=54G`、`MemoryHigh=50G` | `memory.max` \= 57982058496 |
| `MemoryLow`（8b-4，5 層：`user.slice`／`user-1000.slice`／`user@1000.service`／`ai.slice`／`ai-llm-iq3s`） | 32G | 5 層 `memory.low` 都是 34359738368 |
| `CPUWeight`（8b-3） | iq3s 與其他 5 個 LLM profile 1000、`mcp-gateway` 50 | iq3s `cpu.weight` 1000、gateway 50 |
| ComfyUI `MemoryHigh`（8b-5） | **9G** | `memory.high` \= **9663676416** |

- 從 8b-6 的 13G 改回 9G 時，只改了 `zz-d8b-slice.conf` 的一行並加註記，再做 `daemon-reload`。**沒有重啟服務、沒有重跑壓測**。`ai-comfyui`、`ai-llm-iq3s`、`mcp-gateway`、`ai-llm-sidecar` 四個服務都是 `active`。  
- 定案版的 conf 存放在 `evidence_d8b/units_applied/`。全部回滾用 `scripts/rollback_d8b.sh`；pre-D8b 備份在 `/mnt/c/ai_tools/d8b_slice_bak_20261218/`。

### 15.2 定案依據（8b-5 數據）

- 安全面全過：`oom_kill`、oomd、kernel OOM、Xid 都是 0；ai.slice 峰值 40.07 GiB（上限 54G）；plasmashell 全程存活。  
- iq3s 卡頓 11.6 s（8b-4 是 81.4 s）；32K–64K 長文 18/18 都回 HTTP 200。  
- H3 18/18 success，中位數 99.56 s（+6.9%）。這個代價已被接受。

### 15.3 誠實記帳：還沒達到的部分

- **32K 內的併發 decode 中位數是 47.7 tok/s**（沒有 Blender 時 48.8），**距離 50 tok/s 還差 2.3 tok/s**。  
- 無併發時的 S-Decode 實測 **50.3 tok/s**（49.6／50.3／50.8）。固定暖機時 36K–74K 長文的 decode：8b-6 是 50.0–52.4，8b-5 是 50.2–51.2。  
- 無併發的高上下文（74K／149K／229K）是 49.8／48.6／46.0，沒有達到 ≥ 50（§12.4，這是計算瓶頸，不是記憶體）。  
- 這些缺口**交給下一張工單 `M18-ENGINE-CHECK`**（包含 Strata 參數檢核）處理；必要時再走 Plan B（CCD 隔離）。  
- 桌面 `app.slice` ≥ 10 GiB、zram 不衝到 7G/8G 這兩項沒有達成。**`zram 8G → 16G` 另案評估**。