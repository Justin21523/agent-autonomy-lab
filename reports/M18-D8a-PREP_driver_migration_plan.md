# M18-D8a-PREP：NVIDIA 595 → 580-open 維護窗前置盤點與離線回滾包

- 日期：2026-12-18  
- 狀態：**prep 已完成、已驗證（dry-run／模擬）**。驅動**尚未切換**。本工單沒有安裝或移除任何 NVIDIA 套件，沒有改 GRUB，也沒有重開機。  
- 產出：  
  - 離線回滾包：`/mnt/c/ai_tools/driver_rollback_595_112_07/`（68 個 .deb，2.2 GB）  
  - 切換腳本：`scripts/day8a_switch_to_580_open.sh`  
  - 回滾腳本：`scripts/day8a_rollback_to_595_offline.sh`  
  - 證據：`reports/evidence_d8a_prep/`

---

## 0\. 重點結論

1. **重開機後會開進 `7.0.0-42-generic`**。`/etc/default/grub.d/99-hf3u-kernel-pin.cfg`（2026-11-06）把 `GRUB_DEFAULT` 釘在 42 號核心，`/boot/grub/grub.cfg` 也是這個設定。雖然 48 號核心已經裝好，但不會自動開進 48。  
2. **42 號核心沒辦法用 580 預編譯模組**。`linux-modules-nvidia-580-open-7.0.0-42-generic`（43 號核心也一樣）規定 `nvidia-kernel-common-580` 的版本必須正好是 **580.178.04**。但套件庫現在只有 580.196.07 和 580.142，兩邊版本對不上，所以裝不起來。**結論：改用 DKMS（`nvidia-dkms-580-open` 580.196.07）**，這跟現在 595 的做法一樣，所有有 headers 的核心都會自動編譯。Secure Boot 是關閉的，DKMS 模組可以直接載入。  
3. 回滾包裡有 **68／68 個套件**：61 個用 `apt download` 下載，7 個套件庫已經沒有原版本，改用 `dpkg-repack` 從系統重新打包。**沒有漏掉任何套件**，詳見第 3 節。  
4. 300W 功耗上限由 `ai-power-profile.service`（system unit，enabled）在開機時套用。這個 unit 只依賴 `nvidia-smi`，跟驅動版本無關，所以換到 580 後一樣會自動生效。  
5. CUDA 擴充的相容風險**低**：torch cu130 和 CUDA 13.0 runtime 跟 580（CUDA 13.0）剛好對齊。只有 `nvidia-nvjitlink` 13.4／13.5 這一項需要在切換後實際跑一次確認，詳見第 4 節。

---

## 1\. 核心與 GRUB

| 項目 | 實測值 |
| :---- | :---- |
| `uname -r` | `7.0.0-42-generic`（符合預期） |
| 已安裝核心 | 7.0.0-39（24.04 backport）、**42**、43、44、48（`linux-image-generic` meta → 48） |
| `/etc/default/grub` | `GRUB_DEFAULT=0`，但後面被 grub.d 覆蓋 |
| `/etc/default/grub.d/99-hf3u-kernel-pin.cfg` | `GRUB_DEFAULT="gnulinux-advanced-…>gnulinux-7.0.0-42-generic-advanced-…"` |
| `/boot/grub/grub.cfg`（2026-12-07 08:29，用 asudo 唯讀讀取） | 第 40 行 `set default="…>gnulinux-7.0.0-42-generic-advanced-…"`；`grubenv` 的 `next_entry` 是空的 |
| **重開機後的核心** | **7.0.0-42-generic** |
| Secure Boot | disabled |
| 有 headers 的核心 | 39、42、43、44、48（另有一份殘留的 7.0.0-31 headers，沒有對應 image） |

### 580 預編譯模組對照表

| 核心 | `linux-modules-nvidia-580-open-<kver>` 候選版本 | 要求的 `nvidia-kernel-common-580` | 能不能跟 580.196.07 一起裝 | 採用方式 |
| :---- | :---- | :---- | :---- | :---- |
| 7.0.0-39 | **沒有這個套件** | — | — | DKMS |
| **7.0.0-42（開機核心）** | 7.0.0-42.42 | **\= 580.178.04** | ❌（套件庫沒有 580.178.04） | **DKMS** |
| 7.0.0-43 | 7.0.0-43.43 | \= 580.178.04 | ❌ | DKMS |
| 7.0.0-44 | 7.0.0-44.44+1 | \= 580.196.07 | ✅ | DKMS（不混用預編譯模組） |
| 7.0.0-48 | 7.0.0-48.48 | ≥ 580.196.07 | ✅ | DKMS（不混用預編譯模組） |

`nvidia-kernel-common-580` 在套件庫裡只有：`580.196.07-0ubuntu0.26.04.1`（updates／security）、`580.142-0ubuntu3`（release）。

## 2\. 目前已安裝的 NVIDIA／CUDA 套件（68 個）

完整清單：`reports/evidence_d8a_prep/installed_nvidia_cuda_at_prep.txt`。

- **595 驅動組（17 個，版本都是 `595.112.07-0ubuntu0.26.04.1`）**：`nvidia-driver-595-open`、`nvidia-driver-590-open`（過渡 meta，實際版本是 595）、`nvidia-dkms-595-open`、`nvidia-kernel-common-595`、`nvidia-kernel-source-595-open`、`nvidia-firmware-595-595.112.07`、`libnvidia-{compute,cfg1,common,decode,encode,extra,fbc1,gl}-595`、`nvidia-compute-utils-595`、`nvidia-utils-595`、`xserver-xorg-video-nvidia-595`  
- **CUDA 12.4 apt toolkit（41 個）**：`nvidia-cuda-toolkit 12.4.131~12.4.1-8`、`nvidia-cuda-dev`、`libcublas12` 等  
- **其他**：`linux-firmware-nvidia-graphics`、`nvidia-prime`、`nvidia-settings 615.71.09-2ubuntu1`、`libnvidia-egl-wayland1 1:1.1.21-1ubuntu1`、`nvidia-container-toolkit(-base) 1.20.1-1`、`libnvidia-container{1,-tools} 1.20.1-1`、`cuda-keyring 1.1-1`、`screen-resolution-extra`  
- 目前**沒有任何 hold**（`apt-mark showhold` 是空的）。  
- `unattended-upgrades` 有開，而且允許 `${distro_codename}-security`。580 和 595 都在 `resolute-security`，所以**切換後一定要 hold**，否則安全更新可能把 595 裝回來。

### 切換時 apt 實際會做的變動（`apt-get -s`，`--no-install-recommends`）

- **移除 16 個**：上面 595 驅動組扣掉 `nvidia-firmware-595-595.112.07`（這個會保留下來）。  
- **安裝 16 個**：`nvidia-driver-580-open`、`nvidia-dkms-580-open`、`nvidia-kernel-common-580`、`nvidia-kernel-source-580-open`、`nvidia-firmware-580-580.196.07`、`libnvidia-{compute,cfg1,common,decode,encode,extra,fbc1,gl}-580`、`nvidia-compute-utils-580`、`nvidia-utils-580`、`xserver-xorg-video-nvidia-580`。  
- CUDA 12.4、container toolkit、`nvidia-settings`、`nvidia-prime` **都不受影響**（不會被移除）。  
- 如果不加 `--no-install-recommends`，會多裝 5 個 i386 函式庫。目前的 595 沒有裝 i386，所以腳本加上這個參數，維持一樣的安裝範圍。

證據：`reports/evidence_d8a_prep/switch_sim.txt`

## 3\. 595.112.07 離線回滾包

目錄：`/mnt/c/ai_tools/driver_rollback_595_112_07/`（ext4，2.2 GB）

| 檔案 | 說明 |
| :---- | :---- |
| `apt/` | 61 個 .deb，用 `apt download` 下載官方原檔（`tw.archive.ubuntu.com`／`security.ubuntu.com`） |
| `repack/` | 7 個 .deb，用 `dpkg-repack` 從目前系統重新打包 |
| `SHA256SUMS` | 68 行；`sha256sum -c` 全部 OK。這個檔本身的 sha256 是 `24b320d1d66c556ebd37150e0e7f4a34ea2f5b5f8711d5b3f9f942ebd97019fa` |
| `PACKAGES.tsv` | 來源、套件、arch、版本、大小、檔案 |
| `INSTALLED_AT_PREP.txt` | 盤點當下 `dpkg -l` 的精確版本 |

### 🔴 套件庫已經沒有原版本、改用 `dpkg-repack` 的 7 個套件

這 7 個在 `apt-cache policy` 裡只剩 `/var/lib/dpkg/status`（版本 100），沒辦法 `apt download`：

| 套件 | 已安裝版本 | 為什麼套件庫沒有 | 處理方式 |
| :---- | :---- | :---- | :---- |
| `nvidia-settings` | 615.71.09-2ubuntu1 | 套件庫只有 510.47.03-0ubuntu7，原本的來源已經移除 | dpkg-repack |
| `libnvidia-egl-wayland1` | 1:1.1.21-1ubuntu1 | 套件庫只有 1:1.1.21-1 | dpkg-repack |
| `nvidia-container-toolkit`、`-base` | 1.20.1-1 | `/etc/apt/sources.list.d/nvidia-container-toolkit.list.disabled` | dpkg-repack |
| `libnvidia-container1`、`-tools` | 1.20.1-1 | 同上（Ubuntu 只有 1.19.0） | dpkg-repack |
| `cuda-keyring` | 1.1-1 | `/etc/apt/sources.list.d/cuda-ubuntu2404-x86_64.list.disabled` | dpkg-repack，並且**手動移除一個 conffile**（說明如下） |

- 系統沒有裝 `dpkg-repack`。為了不改動系統，這次只把官方的 `dpkg-repack 1.54build1` .deb 下載到 scratchpad、解開後執行（`fakeroot -u /usr/bin/perl …`），**沒有安裝**。  
- 每個重新打包的 deb，檔案清單都跟 `dpkg -L` 比對過，完全一致。  
- `cuda-keyring` 的原始 conffile `/etc/apt/sources.list.d/cuda-ubuntu2404-x86_64.list` 已經被改名成 `.disabled`，所以 dpkg-repack 會失敗。這次是從 conffiles 清單移掉這一項之後再打包。這樣回裝時**不會把已經停用的 CUDA 套件庫重新啟用**，跟目前的狀態一致。  
- 這 7 個套件，加上 CUDA 12.4 等其他 44 個輔助套件，**切換時都不會被移除**。回滾腳本只會在偵測到它們不見或版本變了時才補裝。

### 核心 17 個 .deb 的 SHA256（前 16 碼；完整值見 `SHA256SUMS`）

```
4a80dd5fce3f28d7  libnvidia-cfg1-595        bae50f40f16210c5  libnvidia-compute-595
ef74bbc7061e71da  libnvidia-common-595      492e06764e82f15a  libnvidia-decode-595
e3ee5f07dcfec600  libnvidia-encode-595      bda15d54144dc76a  libnvidia-extra-595
1ac6b3628543f78d  libnvidia-fbc1-595        461bbf67379553b6  libnvidia-gl-595
90a44473b5b5e5c0  nvidia-compute-utils-595  f3cf875f2e4ebead  nvidia-dkms-595-open
70330074d3c07d1e  nvidia-driver-590-open    a87db3b8b02ff4f3  nvidia-driver-595-open
3aa625c2bbd05382  nvidia-firmware-595-…     1e3480d24e68607d  nvidia-kernel-common-595
f8a8d8c3106187ac  nvidia-kernel-source-595  bdfbd3cdcc524226  nvidia-utils-595
9184517dda4862cc  xserver-xorg-video-nvidia-595
```

### 離線安裝順序驗證

- `dpkg --simulate` 需要 root，而且在目前「595 還裝著」的狀態下，只會顯示重裝，驗證不出什麼。所以改用下面兩種**唯讀**驗證：  
  1. **模擬切換後的狀態**：把 `/var/lib/dpkg/status` 複製一份到 scratchpad，刪掉 16 個 595 條目，再用 `apt-cache show` 補上 16 個 580 條目（標成 installed）。接著用**完全離線**的設定跑 `apt-get -s`（`Dir::Etc::sourcelist=/dev/null`、`sourceparts=/dev/null`、`Dir::State::Lists=<空目錄>`），安裝那 16 個本機 .deb。 結果：**安裝 16、移除 15**（`nvidia-firmware-580` 保留），**沒有任何未滿足的相依**。apt 給出的順序是：先拆 580 → `libnvidia-compute-595` → `nvidia-kernel-common-595` → 其他函式庫 → `nvidia-dkms-595-open` → `nvidia-utils` → `xserver` → `nvidia-driver-595-open` → `nvidia-driver-590-open`。證據：`evidence_d8a_prep/rollback_offline_sim_post_switch_state.txt`。  
  2. 用 asudo 實跑 `day8a_rollback_to_595_offline.sh --dry-run`：SHA 68/68 OK，選到 17 個 .deb，離線模擬 0 變動（目前本來就是 595，符合預期）。  
- 這裡要說清楚：(1) 是在「合成出來的狀態」上做的模擬。真正的回滾要等切換完成後才會實際發生。

## 4\. nvcc 與 CUDA 擴充的相容風險

580.196.07 支援到 **CUDA 13.0**；目前的 595.112.07 支援到 CUDA 13.2（`nvidia-smi` 顯示）。

| 環境 | torch | 本機編譯的擴充 | 跟 580（CUDA 13.0）的相容風險 |
| :---- | :---- | :---- | :---- |
| `nvcc`（`~/miniconda3/envs/ai_env`） | — | nvcc **13.0**（V13.0.88） | **無**。版本跟 580 一致，用它新編的 PTX 不會超出 580 支援的範圍 |
| apt `nvidia-cuda-toolkit` | — | CUDA 12.4 | 無（比 13.0 舊） |
| `comfyui-next/venv` | 2.14.1+cu130 | `sageattention 1.0.6`（純 Triton，沒有 nvcc 編譯的 .so）；Triton 3.8.0 內建的 ptxas 是 **12.9**，由 ptxas 直接產生 sm\_120 cubin，不經過驅動 JIT | **低** |
| 同上（pip CUDA wheel） | — | `nvidia-cuda-runtime 13.0.96`、`nvrtc 13.0.88`、**`nvjitlink 13.4.92`** | runtime／nvrtc 是 13.0，沒問題。**nvjitlink 13.4 比驅動支援的 13.0 新**：torch 用 LTO／JIT 連結（cuFFT callback、部分 cuSPARSE 路徑）時，可能需要 13.4 對應的驅動。**列為切換後必測**（ComfyUI 回歸 1 冷 \+ 3 暖） |
| `3dgen/direct3d_s2/venv` | 2.14.1+cu130 | `spconv_cu124 2.3.8`／`cumm_cu124`；`flash_attn.py` 是純 PyTorch 替身 | 低。spconv cu124 的 PTX 比 13.0 舊；nvjitlink **13.5.37** 同上，列為必測 |
| `3dgen/hunyuan3d_part`、`p3sam`、`3drig/unirig` | 2.7.1+cu128 | `spconv_cu124 2.3.8`；UniRig 的 `flash_attn` 是 SDPA 替身（`0.0-m12-sdpa-shim`） | 無（全部 ≤ 12.8） |
| `nvdiffrast` | — | 找不到已安裝的版本（只有 `spellcast3d` repo 裡的 Windows wheel 和原始碼）；`~/.cache/torch_extensions` 不存在 | 不適用 |
| `flash_attn`（真正的版本） | — | 沒有裝。3 個 3dgen venv 和 unirig 用的都是替身 | 不適用 |

**PTX 不支援（`CUDA_ERROR_UNSUPPORTED_PTX_VERSION`）的風險**：只有用比 13.0 新的工具鏈產生 PTX、再交給驅動 JIT 時才會發生。目前沒有找到用 13.1 以上的 nvcc 編譯的擴充，唯一要注意的就是上面的 nvjitlink 13.4／13.5。

## 5\. 300W 功耗上限的開機套用來源

- **`/etc/systemd/system/ai-power-profile.service`**（enabled，`WantedBy=multi-user.target`，`After=nvidia-persistenced.service`）  
  - `ExecStartPre`：等 `nvidia-smi -L` 有回應，最多等 60 秒  
  - `ExecStart=/usr/local/sbin/ai-power-set rtx5080 300`。安裝在系統上的版本跟 `/mnt/c/ai_tools/power/ai-power-set` 一致（diff 相同）。它用 `nvidia-smi -i 0000:01:00.0 -pl 300` 設定，並且讀回確認。  
- 最近一次開機（2026-12-12 14:11:28）：`/var/log/ai-power-set.log` 記錄 `old_w=360 req_w=300 readback_w=300 result=OK`；目前 `power.limit = 300.00 W`（default 360、max 400）。  
- `rtx5080-fan-controller.service` 裡的 `300` 只是 `StartLimitIntervalSec=300`，跟功耗無關。  
- **換到 580 後**：這個 unit 不綁驅動版本，`nvidia-persistenced` 改由 `nvidia-compute-utils-580` 提供，所以會照常生效。重開機後要確認 `power.limit = 300.00 W`；如果 580 回報的 min／max 範圍不包含 300，`ai-power-set` 會拒絕設定並寫進 log。

## 6\. 兩支腳本（只產出、**沒有執行**；`--dry-run` 已經用 asudo 驗證過）

### `scripts/day8a_switch_to_580_open.sh`

1. 檢查 `SHA256SUMS`：必須有 68 行而且全部 OK，否則中止。  
2. 確認 GRUB 預設核心仍然是 7.0.0-42（同時看 grub.d 和 grub.cfg），並確認 42 有 headers；列出每個核心的 headers 狀態和 Secure Boot 狀態。  
3. 列出正在使用 GPU 的程序。腳本**不會停服務**，只提醒先停掉 ComfyUI 和 3D 工作。  
4. 跑 `apt-get -s` 模擬，並檢查**不會移除 linux-、cuda、container、settings、prime 這幾類套件**（dry-run 實測：安裝 16、移除 16）。  
5. 要手動輸入 `YES` 才會繼續（`--yes` 可以跳過）。接著執行 `apt-get install --no-install-recommends nvidia-driver-580-open=580.196.07-0ubuntu0.26.04.1`，並用 `pkg-` 明確移除 16 個 595／590 套件。  
6. 驗證 `dkms status` 裡 `nvidia/580.196.07` 已經裝到 42 號核心，而且 `modinfo -k 7.0.0-42-generic nvidia` 的版本是 580.196.07；不符合就印出「DO NOT REBOOT」。  
7. 對 16 個 580 套件執行 **`apt-mark hold`**，並確認至少 hold 了 16 個。  
8. **不會重開機**，最後提示使用者手動 `sudo reboot`，以及重開機後要做的驗證。

### `scripts/day8a_rollback_to_595_offline.sh`

1. 檢查 `SHA256SUMS`。  
2. 選出核心 17 個 .deb，再加上「不見了或版本變了」的輔助套件。  
3. 對 580 套件執行 `apt-mark unhold`。  
4. **完全離線**跑一次模擬（空的 sources 和 lists），發現未滿足的相依就中止。  
5. 輸入 `YES` 後，在同一個 apt 交易裡移除 580 並從本機 .deb 安裝 595（`--allow-downgrades`），過程中不會連網。  
6. 驗證 DKMS 的 `nvidia/595.112.07` 已經裝到 42 號核心，並檢查 `modinfo` 和套件版本。  
7. **不會重開機**，提示使用者手動 `sudo reboot`。

### 維護窗執行步驟（由 Justin 執行）

```sh
sudo bash /mnt/c/ai_projects/agent-autonomy-lab/scripts/day8a_switch_to_580_open.sh --dry-run
```

```sh
systemctl --user stop ai-comfyui
```

```sh
sudo bash /mnt/c/ai_projects/agent-autonomy-lab/scripts/day8a_switch_to_580_open.sh
```

```sh
sudo reboot
```

重開機後：`nvidia-smi`（580.196.07／CUDA 13.0）、`power.limit` 300 W、ComfyUI H3 回歸 1 冷 \+ 3 暖（基準：暖機中位數 ≤ 97.97 秒、冷啟動 ≤ 115 秒）、direct3d\_s2 smoke（nvjitlink 13.5）。有任何一項失敗就執行：

```sh
sudo bash /mnt/c/ai_projects/agent-autonomy-lab/scripts/day8a_rollback_to_595_offline.sh
```

## 7\. 已知限制

- 回滾的離線模擬是在合成的切換後狀態上做的，不是真的切換後實測。  
- DKMS 會對每一個有 headers 的核心（包含 7.0.0-31 的殘留 headers）編譯模組，預計要花幾分鐘。腳本只強制要求 42 號核心編譯成功。  
- 回滾後 `nvidia-firmware-580-580.196.07` 會留在系統上（apt 模擬結果也是保留），不影響運作。  
- 本工單用 `sudo -n asudo` 做的事（都有記進 agent-guard 稽核）：唯讀讀取 `/boot/grub/grub.cfg`，以及兩支腳本的 `--dry-run`。沒有其他 root 寫入動作。

## 8\. H3 對接點

- ComfyUI（H3 的生成主力）會受驅動切換影響。切換完成後，必須依 H3 回歸標準重新量測 4 個數字（1 冷 \+ 3 暖），才能把切換標成 verified。