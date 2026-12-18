# M18-D8b：iq3s 基準重校、8b-1 ComfyUI `--cache-none`、8b-2 `ai.slice 54G` 全鏈保護與 30 分鐘併發壓測

- 日期：2026-12-18（21:30–22:40 CST）  
- 執行者：Claude Code（agent-autonomy-lab）  
- 證據目錄：`reports/evidence_d8b/`  
- 狀態標記：8b-1 **verified（PASS）**；8b-2 設定與保護鏈 **verified**；30 分鐘併發壓測 **安全類門檻 PASS、iq3s 解碼門檻 FAIL（44.3 \< 45.27）**  
- 因為「8b-1 與 8b-2 全數達標」這個條件沒有成立，**沒有更新** `workstation_ops/docs/CURRENT_STATE.md`（見 §8）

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
| `mount | grep cgroup2` | `nsdelegate,memory_recursiveprot,memory_hugetlb_accounting`：**`memory_recursiveprot` 已生效** |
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

附帶影響：8b-1 重播重用了 D8a 腳本的輸出前綴，覆寫了 `comfyui/output/d8a_verify/h3_replay/` 下 4 個 `*_00001.safetensors` latent（D8a 的測試產物）。本工單結束時已經把自己產生的 8 個檔案刪除，所以那 4 個 D8a 的 latent 也不在了。它們不是保護資產；D8a 的 mp4 和 JSON 證據都還在。