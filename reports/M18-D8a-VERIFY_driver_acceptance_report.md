# M18-D8a-VERIFY：NVIDIA 580-open 重開機後驗收報告

- 日期：2026-12-18（開機 20:04:29，驗收 20:08–21:05）
- 執行：Claude Code（重開機後新 session）
- 狀態：**verified（驅動相關項目全數通過）**；兩項測試路徑偏差與一個 3d-factory 既有 bug 記在第 5 節，皆非驅動造成
- 單一變因：本工單**沒有**修改 `ai.slice`、ComfyUI 啟動參數（未加 `--cache-none`）、Sidecar、Harness、驅動或任何系統設定。唯一新增的程式是 `scripts/d8a_verify_h3_replay.py`（量測用，只讀寫 ComfyUI 的 `d8a_verify/` 輸出目錄）
- 證據：`reports/evidence_d8a_verify/`

---

## 0. 結論

| 項目 | 結果 |
| :---- | :---- |
| 核心／套件／hold | ✅ `7.0.0-42-generic`、`dpkg --audit` 空、hold 16 個 |
| NVIDIA 驅動與功耗 | ✅ `580.196.07`、CUDA 13.0、`power.limit 300.00 W` |
| R9700 與桌面隔離 | ✅ PPT0 275 W、風扇曲線讀回一致、KWin 只用 iGPU |
| 核心服務 | ✅ 7 項全 `active` |
| iq3s 解碼 | ✅ 31.48 tok/s（重開前 30.32），無退化 |
| ComfyUI H3 回歸（等價路徑） | ✅ 冷 91.75 s、暖中位數 88.33 s；0 OOM、0 PTX |
| Spoke B 單元測試 | ✅ 200 tests OK（skip 1，與 P3-9 相同） |
| 零雲端冒煙 | ✅ 28/28 工具、`:8082` OK、Hermes OK、違規 0 |
| direct3d_s2（nvjitlink 13.5） | ✅ fisherman 54.0 s、0 PTX／JIT 錯誤（另一張輸入 OOM，屬已知限制，見 5.2） |
| TRELLIS2 ＋ FLUX（nvjitlink 13.4） | ✅ FLUX 概念圖成功；trellis32 42.7 s → PUBLISHED，Tier-1／Tier-2 PASS |
| Xid（開機後 21 分） | ✅ 0 次 |
| Xid（開機後滿 1 小時，21:05） | ✅ 0 次，與開機時相同的 27 行，沒有新增 |

**放行結論：580.196.07 open／DKMS 可放行為正式驅動，不需要回滾。**

---

## 1. 系統、驅動、套件與雙卡功耗

### 1.1 核心與套件

| 檢查 | 預期 | 實測 |
| :---- | :---- | :---- |
| `uname -r` | `7.0.0-42-generic` | `7.0.0-42-generic` ✅ |
| `dpkg --audit` | 空 | 空 ✅ |
| `apt-mark showhold \| grep -cE -- '-580\|580-open'` | ≥ 16 | **16** ✅（`libnvidia-{cfg1,common,compute,decode,encode,extra,fbc1,gl}-580`、`nvidia-{compute-utils,dkms-580-open,driver-580-open,firmware-580-580.196.07,kernel-common,kernel-source-580-open,utils}-580`、`xserver-xorg-video-nvidia-580`） |
| `dkms status` | — | `nvidia/580.196.07` 已裝到 39／42／43／44／48 五個核心 |
| `/proc/driver/nvidia/version` | — | `NVIDIA UNIX Open Kernel Module 580.196.07` |

### 1.2 RTX 5080

| 檢查 | 實測 |
| :---- | :---- |
| `driver_version` | `580.196.07` ✅ |
| `power.limit`／`default`／`min`／`max` | **300.00 W** ✅／360／250／400 W |
| `CUDA Version` | **13.0** ✅ |
| `ai-power-profile.service` | `active (exited)`，20:04:38 套用 `cap 360W -> 300W (range 250..400W)`；`/var/log/ai-power-set.log` 讀回 `readback_w=300 result=OK` |

### 1.3 R9700 與桌面隔離

| 檢查 | 實測 |
| :---- | :---- |
| `r9700-production-profile.service` | `active (exited)`；log：`PPT0 confirmed: 275W`、`fan_curve applied and readback-verified: 55:30 62:65 68:90 74:100 82:100` |
| sysfs `power1_cap`（card1，0000:05:00.0） | `275000000`（275 W）✅ |
| `fan_curve` 讀回 | `55C 30% / 62C 65% / 68C 90% / 74C 100% / 82C 100%` ✅ |
| `KWIN_DRM_DEVICES` | `/dev/dri/igpu-card`（→ `card2`＝iGPU 7c:00.0）✅ |
| KWin 是否佔用 5080 | 否 ✅。`nvidia-smi` 的 Processes 沒有 kwin_wayland；`lsof` 看到 5080（`card0`／`renderD130`／`/dev/nvidia*`）的使用者只有 ComfyUI、ai-llm 相關 python、Brave GPU 程序、`nvidia-smi` |
| 備註 | SDDM greeter 的 `Xorg`（root，PID 3473）在 5080 上佔 4 MiB（G 類）。這是 greeter，不是 KWin；本工單未處理 |

### 1.4 核心服務

| 埠／服務 | 狀態 |
| :---- | :---- |
| `:8080` `ai-llm-iq3s` | active ✅ |
| `:8082`／`:8083` `ai-llm-sidecar` | active ✅ |
| `:8770` `mcp-gateway` | active ✅ |
| `:8188` `ai-comfyui` | active ✅ |
| `:4096` `opencode-server` | active ✅ |
| `gpu-lease` | active ✅ |

### 1.5 iq3s 解碼對照（R9700）

與重開前同一個 `curl`（`:8082`、`llm-local/iq3s`、`max_tokens=256`、`temperature=0.6`、`enable_thinking=false`、同一 prompt），各 1 次：

| | completion_tokens | wall_s | tok/s（completion／wall） |
| :---- | :---- | :---- | :---- |
| 重開前（Justin 提供） | 143 | 4.717 | **30.32** |
| 重開後 | 173 | 5.495 | **31.48** |

重開後 server 端 `timings`：prompt 48.2 tok/s、decode **37.1 tok/s**（`predicted_n=173`、`predicted_ms=4665.5`）。溫度 0.6，所以輸出長度不同；兩邊都只有 1 次，只能說明**沒有明顯退化**，不能拿來算精確差異。

---

## 2. 真實 GPU 煙霧與相容性（逐項依序，不併發）

### 2.1 ComfyUI H3 回歸（sageattention、nvjitlink 13.4）

**正式路徑被擋**：`ops/acceptance/m2s3c2_group.py`（M13-6e 用的正式驅動腳本）在 reroll 時收到 h3-studio 回傳 `409 H3_PROMPT_CONTRACT_AUDIT_FAILED: SHADOW_ORIGIN (server-recompiled prompt does not match)`，請求還沒送到 ComfyUI 就被擋下（`evidence_d8a_verify/h3/runs.log`）。原因是 H3 後來加上的 production prompt contract 會擋這個舊測試片段的 prompt，與驅動無關。修這個要改 H3 程式碼，依原則須先經核准，所以本工單沒有修。

**改用等價路徑**：`scripts/d8a_verify_h3_replay.py` 從 candidate #78 的 MP4 metadata 取出完整 ComfyUI API graph（M13-6e 暖機第 3 次，90.94 s 那一次），直接送到 `:8188`。每次只改兩個欄位：`RandomNoise.noise_seed`（每次換新 seed，同 H3 reroll，也避免 ComfyUI 快取）與輸出 `filename_prefix`（改到 `output/d8a_verify/h3_replay/`，不寫進 h3_studio candidate 目錄）。計時方式跟 H3 相同：`/history` 的 `execution_start` 到 `execution_success`。冷啟動是 `systemctl --user restart ai-comfyui` 後的第 1 次。

| 次 | seed | exec_s | 基準 |
| :---- | :---- | :---- | :---- |
| 冷（重啟後第 1 次，ready 5.0 s） | 111525471636144228 | **91.75** | ≤ 115 ✅ |
| 暖 1 | 5137211640592776019 | **88.65** | |
| 暖 2 | 5185134708842129046 | **88.19** | |
| 暖 3 | 4266506465252910690 | **88.33** | 中位數 **88.33** ≤ 97.97 ✅ |

- 對照 595 時期（M13-6e，v0.47.1）：冷 100.08 s；暖 94.50／89.89／90.94 s，中位數 90.94 s。
- 4 次都 `success`；ComfyUI log 沒有 PTX／nvJitLink／CUDA error／OOM／Traceback；同時段 kernel log 沒有 Xid 或 OOM kill。
- ComfyUI 啟動 log 顯示 `Using sage attention`。
- ComfyUI 程序（PID 22131）的 `/proc/<pid>/maps` 確認已載入 `nvidia/cu13/lib/libnvJitLink.so.13`（pip 版本 13.4.92）與 `libnvrtc.so.13`。這只證明 nvJitLink 已載入且整條流程沒有出錯；**無法證明** H3 graph 實際走到 LTO JIT 連結的那段程式。
- 限制：這是等價路徑，不是正式 review loop（沒有經過 h3-studio Planner／contract）。量到的 ComfyUI 執行時間跟正式路徑是同一段計算。

### 2.2 Spoke B（`/mnt/c/ai_projects/3d-factory`）

| 項目 | 指令 | 結果 |
| :---- | :---- | :---- |
| 單元測試 | `python3 -m unittest discover -s tests -v`（GPU 閒置時） | **Ran 200 tests in 126.1 s, OK (skipped=1)** ✅；skip 是 `VLM_QC_LIVE=1` 實機端點，與 P3-9 相同 |
| 零雲端冒煙 | `scripts/local_zero_cloud_smoke.py` | `all_ok: true`；工具 17＋6＋5＝**28 個列出、28 個呼叫、28 個 OK**；`:8082` `llm-local/iq3s` OK（0.78 s）；Hermes bridge OK；**零雲端違規 0**；world planner 來源 `llm-local/iq3s` ✅ |
| direct3d_s2 venv（torch 2.14.1+cu130、`nvidia-nvjitlink 13.5.37`） | `gpu-lease run --class HIGH -- venv/bin/python run.py --images <rgba> --out … --no-paint` | 第 1 次（spruce 輸入）：dense 50 步、sparse512 30 步都跑完，refiner 階段 **CUDA OOM**（14.79 GiB）。第 2 次（fisherman，595 時期 bake-off 通過的輸入）：**`D3DS2_OK` shape 54.0 s、peak 13,923 MiB、543,040 faces** ✅。兩次 log 都沒有 PTX／nvJitLink／CUDA error |
| FLUX 出圖 | `hermes_bridge submit`（text→3D 路徑，概念圖引擎 `flux`） | 概念圖 worker 經 `gpu-lease` 跑完、rc=0，產出 `concept_rgba_try0.png`（鐵製提燈）✅。之後 3d-factory 自己的程式碼丟出 `NameError`（見 5.3），所以 text→3D 這條沒有跑完 |
| TRELLIS2 資產 | `hermes_bridge submit`（image→3D，參考圖＝上面那張 FLUX 概念圖，`mock_vlm=false`） | `d8a_verify_iron_lantern_img` **PUBLISHED** ✅：`trellis32` 經 ComfyUI 42.7 s（`oom=false`、`fallback=false`、upsample 1024）→ retopo 14,000 tris → Tier-1 QC PASS（rc=0）→ Tier-2 VLM（`llm-local/iq3s` 實審）`overall_pass: True`；`qc_sheet.jpg` 六視角目視正常 |

---

## 3. 核心錯誤與 Xid 觀察

指令：`journalctl -b -k | grep -Ei 'NVRM: Xid|amdgpu.*(timeout|reset|ring)|gpu hang'`

| 次 | 時間（開機後） | 符合行數 | `NVRM: Xid` | 說明 |
| :---- | :---- | :---- | :---- | :---- |
| 1 | 20:25:44（21 分） | 27 | **0** ✅ | 26 行是開機時正常的 `amdgpu … ring … uses VM inv eng` 訊息（被 `ring` 比對到）；1 行是 iGPU（7c:00.0）顯示的 `[drm] REG_WAIT timeout … optc31_disable_crtc`，發生在開機 20:04:36，不是 R9700 也不是 5080 |
| 2 | 21:05:00（滿 1 小時） | 27 | **0** ✅ | 跟第 1 次完全相同的 27 行（都在 20:04:36 開機時），20:04:36 之後**沒有新增**任何符合行 |

整個驗收期間 5080 實際跑過：H3 graph 4 次、direct3d_s2 2 次（含 1 次 OOM）、FLUX、TRELLIS2、200 項單元測試。R9700 跑過 iq3s 解碼、冒煙與 Tier-2 VLM。

---

## 4. 證據檔（`reports/evidence_d8a_verify/`）

- `h3/`：正式路徑被擋的 `runs.log`、`d8a_verify_{cold,warm}.json`；等價路徑的 `h3_c78_reference_graph.json`、`h3_replay_result.json`、`h3_replay.out`
- `spoke_b/unittest.log`、`spoke_b/local_zero_cloud_smoke_report.json`（含三個 server 的 stderr log 與 guard）
- `spoke_b/direct3d_s2/`：`run1_spruce_oom.log`、`run2_fisherman.log`、`engine_stats_d3d.json`、兩張輸入圖
- `spoke_b/trellis2/`：`run1_text_submit.*`（NameError）、`run2_img_submit.json`、FLUX 概念圖、`qc_sheet.jpg`、Tier-1／Tier-2 報告、`pipeline_telemetry.json`
- `xid_check1.txt`、`xid_check2.txt`、`xid_check2_meta.txt`
- 冒煙腳本產生的大型工作目錄（約 90 MB GLB 與中間檔）已移到 `/mnt/backup6tb/m18_d8a_verify_smoke_workdir/`，沒有 commit

## 5. 偏差與既有問題（都不是驅動造成）

1. **H3 正式路徑被 production contract 擋下（`SHADOW_ORIGIN`）**：`m2s3c2_group.py` 拿的是舊測試片段（episode 7 clip 1），它的 prompt 跟 server 重新編譯的結果不一致。修法需要改 H3（`candidate_adapter.py`／`contract.py`）或換一個符合 contract 的測試片段，**要先經 Justin 核准**。在那之前，H3 回歸只能用本報告的等價路徑量測。
2. **direct3d_s2 refiner OOM 跟輸入有關**：595 時期 bake-off 就只有 3/8 通過（`3dgen/common/engines_status.md`：`3/8 (OOM, 16 GB)`；通過的是 catknight／fisherman／robot）。本次 spruce 輸入 OOM，fisherman 通過，結果跟 595 一致。
3. **3d-factory text→3D 路徑既有 bug**：`src/asset_factory/generators/dispatcher.py:732` 用了未定義的 `stdout_txt`（應為 `proc.stdout`），在 `3baf5a2`（2026-12-17）引入。概念圖成功後一定會丟 `NameError`，所以 Web／Discord／Hermes 只給 prompt 的生成目前都會失敗。本工單依單一變因原則**沒有修**，建議另開工單（一行修正加一項測試）。

## 6. H3 對接點

- H3 生成主力 ComfyUI 在 580 下表現：冷 91.75 s、暖中位數 88.33 s，都比 595 時期的基準快，sageattention 正常，nvJitLink 13 已載入且沒有錯誤。
- H3 的正式回歸路徑（review loop）目前被 H3 自己的 prompt contract 擋住（5.1）。下次升級驗收前，需要決定要修測試片段還是更新回歸腳本。
