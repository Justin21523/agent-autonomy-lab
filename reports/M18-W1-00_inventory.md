# M18-W1-00 唯讀實機基準盤點報告

- 盤點時間：2026-12-18 15:36–15:40（遠低於 45 分鐘時間盒；無 `SKIPPED(timebox)` 項目，僅有下列「需 sudo 而略過」項）  
- 性質：純唯讀。未重啟任何 service、未切引擎、未寫入 `/sys`、未執行 `local_zero_cloud_smoke.py`、未呼叫任何 MCP 工具。  
- 機器可讀版：[M18-W1-00\_inventory.json](http://M18-W1-00_inventory.json)  
- 誠實揭露的偏離（皆未造成狀態變更）：  
  1. `llama-server --version`（Vulkan 版）會列舉 Vulkan 裝置（出現 radv 警告），未載入模型、無運算。  
  2. `torch.version.cuda` 以 `CUDA_VISIBLE_DEVICES=""` 匯入 torch，僅讀靜態字串。  
  3. 需要 sudo 的項目（`dmesg` 韌體行、`nft list ruleset`、debugfs）未執行，改用 sysfs／journal 取代。  
  4. `/mnt/c/ai_tools/ai-llm/sidecar` 非 git repo，`git log -1` 無法提供。

## A. 專項目錄、系統版本、GPU、引擎、Harness

### A1 repo 與同步

| 項目 | 結果 |
| :---- | :---- |
| branch / HEAD | `master` / `d99fcfa`；`git status`：僅 1 個未追蹤檔（DR-M18-1 `.md`，檔名含 U+2044） |
| remote | `git@github.com:Justin21523/agent-autonomy-lab.git` |
| `core.hooksPath` | `/home/justin/.local/share/git-hooks/agent-autonomy-lab` |
| `.sync/manifest.json` | 存在（被 `.gitignore` 忽略）；**登錄於** `workspaces.json`（drive\_folder=`agent-autonomy-lab`） |
| 注意 | manifest 內 DR-M18-1 的鍵含 **ASCII `/`**（`Hermes/OpenClaw/Discord Bot`），與磁碟檔名（U+2044）不同 → 見紅旗 R9 |

### A2 系統與桌面

| 項目 | 值 |
| :---- | :---- |
| kernel / OS | `7.0.0-42-generic` / Ubuntu 26.04.1 LTS |
| **systemd** | **259 (259.9)** ✅（滿足「255 或 259+」） |
| plasmashell / kwin\_wayland | 6.6.7 / 6.6.7 |
| xdg-desktop-portal(-kde/-gtk/-gnome) | 1.21.1 / 6.6.7 / 1.15.3 / 50.0 |
| pipewire | 1.6.2 |
| mesa-vulkan-drivers | 26.2.4（amd64+i386） |
| libei1 / libeis1 | 1.5.0-3 |
| fcitx5 / fcitx5-chewing | 5.1.19 / 5.1.10 |

### A3 GPU

**R9700**（card1，`05:00.0`，renderD128）

- `/opt/rocm/.info/version` \= **7.2.3**；`rocm-smi` **未安裝**（改讀 hwmon sysfs）。  
- 功耗上限 `power1_cap` \= **275 W** ✅（max 330 W，default 300 W）。  
- 韌體（sysfs）：smc `0x00684f00`、sos `0x003a1214`、mes `0x91`、pfp `0x6c`、me `0x0c08`、mec `0x0d66`、rlc `0x00be7da0`、vcn `0x0910d001`；VBIOS `113-R9700AT-F50`。  
- 風扇曲線：`/sys/class/drm/card1/device/gpu_od/fan_ctrl/fan_curve`＝55°C/30%、62°C/65%、68°C/90%、74°C/100%、82°C/100%。  
- 套用腳本：`/mnt/c/ai_tools/power/r9700-fan-profile.sh`（root 快照 `/usr/local/libexec/r9700-profile/`）；開機單元 `r9700-production-profile.service` **enabled、active(exited)、Result=success**（自 12-12 14:11）。另有 `r9700-sensor-watchdog.service`（user，enabled）。

**NVIDIA RTX 5080**：Driver **595.112.07**（open kernel module）、CUDA 13.2、Power Limit **300 W** ✅（default 360 W）、Persistence **Disabled**。

### A4 R9700 三引擎

| 引擎 | 狀態 | 版本／路徑 |
| :---- | :---- | :---- |
| **Strata**（現行，`ai-llm-iq3s`） | running（已 4.7 天） | 二進位 `/home/justin/strata_v0145_lab/build-gfx1201/strata`；binary 字串版本 **0.1.45**（即 v0145）；原始碼 `strata_src_v2` CMake 為 0.1.43；**無 git hash（無 .git）**；磁碟上**找不到 `v0.2.29`** |
| Strata 設定檔 | `/mnt/c/ai_tools/ai-llm/strata_iq3s.json` | `--vision` 已啟用；視覺 `strata-vision`（Vulkan）；`/health` 回 `images:true`、`max_context 262144` |
| Strata 啟動旗標 |  | `--mmap-experts --expert-cache auto --prefill auto --spec 4 --max-context 262144 --kv int8 --pool-workers 15 --vram-reserve-mib 3072 --kv-resident 16384 --prompt-cache-every 4096 --reasoning-effort medium --vision` |
| `vllm-radiance` | inactive | podman 映像 `localhost/vllm-radiance:0.9.3-d45694209`；`thinking_token_budget` 出現在 paiton plugin `target_head_policy.py`，**伺服器端是否接受未驗證**（引擎未啟動，不得為此啟動） |
| `llama-server` | 未執行 | build **9235 (d14ce3dab)**（Vulkan r9700 版與 newglslc-clean 版相同）；CUDA 版缺 `libcudart.so.13`（無法載入） |

### A5 Harness 與 `:8770`

| 工具 | 版本 |
| :---- | :---- |
| pi / pi-local | 1.5.2 |
| opencode / opencode2 | 1.18.34 / v2.5.1 |
| omp / omp-local | `omp` 不在 PATH；`omp-local` 為 bun 包裝 |
| hermes | **v0.23.6**（2026.9.24；CURRENT\_STATE 寫 0.23.5） |
| openclaw | 2026.5.18 (50a2481) |
| claude / claude-local | 2.1.348 / 包裝腳本 |
| `:8770` gateway | Python **3.14.4**、FastMCP **4.2.7** |
| Spoke B `.venv-mcp` | Python 3.10.18、FastMCP 4.1.8 |

**`:8770` Spoke B 工具註冊（僅 `initialize` \+ `tools/list`，未呼叫任何工具）**：`/mcp/3d_create` \= **17** ✅、`/mcp/3d_game` \= **6** ✅、`/mcp/3d_world` \= **5** ✅。

### A6 各 CUDA 使用者的 torch runtime（供 580-open 相容性判斷）

| venv | torch / CUDA |
| :---- | :---- |
| comfyui-next（含 TRELLIS2 節點） | 2.14.1+**cu130** |
| 3dgen：direct3d\_s2、holopart、hunyuan21、hunyuan2mv、partcrafter、partpacker | 2.14.1+**cu130** |
| 3dgen：hunyuan3d\_part、p3sam | 2.7.1+**cu128** |
| 3dgen：comfy\_rocm | 2.14.1+rocm7.2（HIP，不依賴 NVIDIA 驅動） |
| 3d-factory `.venv-mcp` | 2.9.1+**cu130** |
| 3dgen/common、3d-factory `.venv-bot` | 無 torch |

判讀：cu130 需要驅動支援 CUDA 13.0（580 系列即屬此級）；cu128 向下相容。TRELLIS 沒有獨立 venv，走 comfyui-next。**結論：降到 580-open 對現有 venv 無明顯相容性阻礙，但 `libcudart.so.13` 缺失的 llama.cpp-cuda 本來就不能用（與驅動無關）。**

## B. 埠號

- **非 `127.0.0.1` 綁定的 listener：無。** 僅 `127.0.0.53/54:53` 解析器（仍屬 loopback 範圍）；`6379`、`18789`、`631` 另有 `[::1]` 綁定。  
- 全量快照已檢視；登記埠實際監聽：`8080`（strata）、`8082`/`8083`（sidecar）、`8090`、`8188`、`8770`、`8790`、`18779`、`18789`、`29988`、`3080`、`4096`、`8000`。

| 埠 | 結果 | 埠 | 結果 |
| :---- | :---- | :---- | :---- |
| 8080 | strata（pid 804661） | 8790 | 監聽中 |
| 8082 | sidecar | 8792 / 8793 / 8795 | 空置 |
| 8083 | sidecar Trace | 9222 / 5900 / 6080 | 空置 |
| 8084 / 8085 | 空置 | 6379 | 監聽（127.0.0.1＋::1） |
| 8770 | mcp-gateway | 6380 | 空置 |
| 8774 / 8775 / 9105 | 空置 | 18789 | 監聽（127.0.0.1＋::1） |
| 8783 / 8931 | 空置 |  |  |

- **禁用／廢止埠** `8771–8773`、`8778`、`8779`、`8789`：**無任何監聽者**，且在 `~/.hermes ~/.config/opencode ~/.pi ~/.omp opencode2/config` 與 `/mnt/c/ai_tools/*/config*` 內**均未出現** ✅。  
- 藍圖文件仍出現：`DR-M18-1` 含 `:8771`–`:8774` 各 1 次；`DR-M18-3` 含 `8771–8774`、`8778`、`8779` 各 1 次、`8789` 4 次、`8783` 4 次、`8931` 2 次、`9222` 9 次（屬文件內容，非系統設定）。

## C. 記憶體與 cgroup

- `free -h`：總 61 GiB、used 27、available 34；swap 15 GiB 中已用 **12 GiB**（zram 8G zstd 實存 5.7G＋`/swap.img` 8G）；`vm.swappiness=10`。  
- **`ai.slice` 不存在**：無 unit 檔、無 `/sys/fs/cgroup/ai.slice`；`systemctl show ai.slice` 只回 `MemoryMax=infinity`，`MemoryCurrent` 為 `[not set]`，`systemd-cgls /ai.slice` 失敗。  
- 實際歸屬：strata、strata-vision、sidecar、ComfyUI、mcp-gateway 全在 `user@1000.service/app.slice/<unit>`。  
- 現行限制：`ai-llm-iq3s` MemoryMax 47 GiB（50,465,865,728 B）／High 38 GiB；`ai-comfyui`（`memguard.conf`）High 40G／Max 48G（兩者加總 95G \> 61G 實體記憶體）。  
- **`memory.stat`（strata cgroup）**：`anon` 0.39 GB、`file` **7.88 GB**、`file_mapped` **7.78 GB**、`shmem` 4.37 GB、`memory.current` 8.49 GB → `--mmap-experts` 的 page cache **確實計入 cgroup**。ComfyUI：anon 0.83 GB、file 0.22 GB。  
- `memory.reclaim`：根 cgroup 與各服務 cgroup 皆存在（root 0200 寫入專用）；**`/sys/fs/cgroup/ai.slice/memory.reclaim` 不存在**（因 slice 不存在）。核心 7.0 \> 6.9，理論支援 `swappiness=` 參數，但**需寫入才能驗證，故未驗證**。  
- ComfyUI 現行旗標：`--listen 127.0.0.1 --port 8188 --cuda-device 0 --vram-headroom 2 --disable-pinned-memory --use-sage-attention --preview-method auto --disable-partner-nodes`（**無 `--cache-none`**）。unit 基底描述 0.46.2、drop-in 描述 0.47.1（版本標註不一致）。

## D. GPU 拓撲與穩定性

- `by-path`：`01:00.0`＝NVIDIA（card0／renderD130）、`05:00.0`＝R9700（card1／renderD128）、`7c:00.0`＝iGPU Raphael（card2／renderD129，別名 `igpu-card`）。  
- `KWIN_DRM_DEVICES=/dev/dri/igpu-card` ✅（`~/.config/environment.d/gpu.conf`，且已在 session 環境）→ KWin 合成走 iGPU，不佔 R9700／5080。  
- **`vainfo` 未安裝**，無法列出 VA-API 狀態。  
- **近 7 天核心錯誤：98 行**  
  - 97 行來自 `amdgpu 0000:7c:00.0`（**iGPU**）：12-13 共 83、12-14 共 5、12-15 共 10；含 7 次 ring timeout、7 次 ring reset（皆 succeeded）、6 次 page fault、7 次 `device wedged, but recovered`。**12-16 之後為 0。**  
  - **R9700（05:00.0）= 0。**  
  - 1 行 `NVRM: Xid 8`（RTX 5080，12-15 12:35，pid 3588 python，channel 0x05）。  
- 證據檔（只列名稱與日期）：`~/r9700_incident_20261106`（2 檔，11-06）、`~/r9700_smu_evidence`（3 檔，10-13）、`~/hf3u_r9700_incident_evidence`（5 子目錄＋1 json，11-06～11-07）、`~/hf3u_driver_migration`（3 子目錄＋腳本／日誌，11-06～11-08）。  
- `nvidia-smi` 計算程序：僅 ComfyUI pid 1857467（562 MiB）。`gpu-lease status`：daemon 正常、無 lease／無等待、R9700 profile=`iq3s`、MemAvailable 34.47 GiB。

## E. Sidecar `:8082` 與 Trace `:8083`

- 路徑 `/mnt/c/ai_tools/ai-llm/sidecar`（`sidecar.py` 533 行、`normalize.py` 460、`tracebuf.py` 523）；**非 git repo**（只有 `.before_m17d4`／`.before_p12` 備份）；unit `ai-llm-sidecar.service`（`MemoryMax=256M`，`Restart=on-failure`）。  
- `/v1/models`：200，`llm-local/iq3s` 為預設，`input_modalities=[text,image]`，`n_ctx=262144`。  
- 原始碼 grep（`sidecar.py`＋`normalize.py`＋`tracebuf.py`）：

| 項目 | 命中 | 判讀 |
| :---- | :---- | :---- |
| `stream_guard` | 0 | **尚無** |
| `finish_reason` / `reasoning_content` / `tool_calls` | 9 / 9 / 17 | 已有欄位正規化／鏡射；是否有 tool\_calls 串流**緩衝**需 W1-01 讀碼確認（`sidecar.py` 註明 SSE 逐事件轉發、不緩衝） |
| 圖片縮放 `1408`／`768` | 0 | **尚無** |
| `thinking_budget` 轉譯 | 0 | **尚無**（只有 `enable_thinking`／`reasoning_effort` 對應） |

- **`:8083` 14 天基線：無法取得。** Trace 為記憶體環形緩衝（`MAX_SESSIONS=50`、64 MiB），目前只涵蓋 **2026-12-18 09:17–09:57（約 40 分鐘）**。該視窗：50 輪、`finish_reason=length` **7**、`content==""` 且有 reasoning 且無 tool call **6**、HTTP 400 **0**、reasoning 字元 P50 **1294**／P95 **1583**／Max **1583**（僅 7 輪有 reasoning）。**樣本小且來自單一探測客戶端（3D RPG 畫面描述），不得當作 14 天基線。**  
- 補充（sidecar jsonl，僅 metadata，12-11～12-18 共 8 天）：4,064 筆請求；200＝3,956、400＝5、502＝41、status 空＝62；無 finish\_reason／reasoning 資訊。

## F. Harness 設定病灶（對齊 ADR-001）

1. **pi `models.json`**：`llm-local/{iq3s,fast,q6}` 與 `qwen-local` 全為 `input:["text"]`（引擎／sidecar 已宣告支援 image）；`maxTokens=16384`；`contextWindow` 262144／200000／131072；另有 `ai-llm-local`、`ai-llm-proxy(:8090)` 兩個重複 provider。`settings.json`：`defaultProvider=llm-local`、`defaultModel=llm-local/iq3s`、`enabledModels=["llm-local/*"]`。`extensions/`：**無**。  
2. **opencode／opencode2**：`provider.llm-local.models.{iq3s,fast,q6}` `reasoning:true`、`limit.output=16384`；**無 `compaction` 區塊（含 `prune`）**、**無 `modalities`**；`local/qwen-local` 無 `reasoning` 欄位。兩份設定相同。  
3. **omp**：`models.yml` 的 provider `llm-local` 下 model id 為 `llm-local/iq3s`；但 `omp-local` 包裝腳本預設 `--model "${LLM_LOCAL_MODEL:-llm-local/llm-local/iq3s}"`（**確實寫成雙重前綴**）。依 `provider/id` 解析規則會解析為 provider＝`llm-local` \+ id＝`llm-local/iq3s`，理論上可解析；**未實跑驗證**（實跑會呼叫 LLM）。  
4. **Hermes `ailocal`**：`fallback_providers` **鍵不存在**（預設 profile 為 `[]`）；`max_iterations` **鍵不存在**，僅有 `agent.max_turns=100`。OpenClaw 2026.5.18，gateway 以 `User=agent` 經 `/usr/local/libexec/openclaw-sandbox`（bwrap 0.11.1，`--unshare-user/pid/ipc/uts/cgroup`、`--disable-userns`）；`nftables.service` **inactive**，但 `agent-netguard` 為 active。  
5. **付費雲端參照（只列檔名＋鍵名）**：  
   - `~/.hermes/.env`：**有效鍵**僅 `BRAVE_SEARCH_API_KEY`、`DISCORD_BOT_TOKEN`（另有 `BROWSERBASE_*`／`TERMINAL_*` 等設定項）；openrouter／anthropic／gemini／groq／openai／together 皆為**註解樣板**。  
   - `~/.pi/agent/models-store.json`：含 google／anthropic／deepseek 模型目錄（cloud `baseUrl`），**僅為目錄，未啟用**（`enabledModels` 為 `llm-local/*`）。  
   - `models.json`／`opencode.json`／`opencode2` `opencode.json`／`omp models.yml`：無雲端 provider。`apiKey` 欄位位置：pi `models.json`×3、opencode×2、opencode2×2、omp×2（值未列印）。

## G. 安全閘與備份工具

| 工具 | 位置 | 狀態 |
| :---- | :---- | :---- |
| agent-gate | `~/.local/bin/agent-gate` → `/mnt/c/ai_tools/agent-gate/agent-gate`（git repo） | 最後 gateway 日誌 2026-12-18 10:04 |
| asudo | `/usr/local/sbin/asudo`（12-11） | CLI，無 unit |
| agent-kill | `~/.local/bin/agent-kill` → `/usr/local/sbin/agent-kill`（12-11） | CLI，無 unit |
| W2 Guard | `agent-guard-w2.service` | active（自 12-12 17:11），最後日誌 12-18 13:53 |
| 其他 | `agent-netguard`、`agent-guard-audit-lock.timer` | active |

`ai-backup-edits --help`：**預設平放 `~/Downloads/` 根目錄**（`--prefix` 預設無、`--write-manifest` 需自行指定；`~/Downloads` 目前已有 4,314 個項目，覆蓋風險存在，故本次使用唯一前綴）。

## H. Day 8a 驅動切換預檢

- `nvidia-driver-580-open`：未安裝；候選 **580.196.07-0ubuntu0.26.04.1**（resolute-updates／security）。  
- **`linux-modules-nvidia-580-open-7.0.0-42-generic`：有預編譯模組**（候選 7.0.0-42.42；另有 \-43／-44／-48）→ **現行核心不需走 DKMS**，✅ 不標紅。  
- DKMS 現況：`nvidia/595.112.07` 已為 31／39／42／43／44 建置；`mediatek-mt7927/2.16` 亦有。現裝 `nvidia-dkms-595-open`、`nvidia-driver-595-open`、`nvidia-driver-590-open`（meta，版本 595.112.07）→ 降級需先處理這三個套件的衝突。  
- `mokutil --sb-state`：**SecureBoot disabled** → 無需 MOK 簽章。  
- `cuda-checkpoint`：**未安裝**，無 apt 候選；`/etc/apt/sources.list.d/cuda-ubuntu2404-x86_64.list.disabled` 與 `nvidia-container-toolkit.list.disabled` 均為停用狀態。**它對驅動版本的最低需求未能離線驗證**（需安裝前於 NVIDIA 官方文件確認），不做猜測。

---

## 與藍圖（DR-M18-1～3、DR-M18-Discord）的落差摘要

| \# | 藍圖／現況文件的說法 | 實機 | 落差 |
| :---- | :---- | :---- | :---- |
| 1 | `ai.slice` `MemoryMax=54G`（DR-M18-3） | **`ai.slice` 根本不存在**；各服務在 `app.slice`，現限 Strata 47G／ComfyUI 48G | 需新建 slice 並遷移 unit |
| 2 | Strata `v0.2.29`（DR-M18-1，3 處） | 實機為 v0145（binary 0.1.45），無 git hash | 版本名稱需修正或確認是否另有新版 |
| 3 | systemd `255`（DR-M18-3 提 7 次） | **259** | 腳本比對應接受 259+ |
| 4 | DR-M18-1 拓撲 `:8771–:8774` | 該段埠皆空置且為廢止埠 | 文件需更正（`:8774` 現為 `memory-hub-mcp` planned） |
| 5 | DR-M18-3 仍出現 `8778/8779/8789` | 廢止 | 文件殘留 |
| 6 | CURRENT\_STATE：Hermes 0.23.5 | 0.23.6 | 同步 |
| 7 | CURRENT\_STATE「NVIDIA 驅動 595.112.07」 | 吻合 | ✅ |
| 8 | Sidecar 需 `stream_guard`／圖片縮放 1408×768／`thinking_budget` 轉譯 | 三者**皆未實作** | W1-01 的實作範圍 |
| 9 | ADR-001「四病灶」 | pi `input:["text"]`、opencode 無 compaction／modalities、omp 雙前綴（理論可解析）、hermes 無 fallback／max\_iterations | 病灶屬實 |
| 10 | 14 天 Trace 基線 | 只有約 40 分鐘／50 輪；jsonl 僅 8 天且無 finish\_reason | **基準資料不足** |

## 紅旗風險清單

| 等級 | 編號 | 內容 | 建議 |
| :---- | :---- | :---- | :---- |
| 🔴 | R1 | `ai.slice` 不存在 → Day 8b `MemoryMax=54G` 與 `memory.reclaim` 路徑沒有落點；現有兩個大型服務 MemoryMax 合計 95G \> 實體 61G | Day 8b 先建 `ai.slice` 並用 `Slice=` 遷移，再訂總額 |
| 🔴 | R2 | **無法取得 `:8083` 14 天基線**（環形緩衝僅 50 輪） | W1-01 動手前先開 `record` 或改採 jsonl 加欄位，否則沒有 before/after 對照 |
| 🟠 | R3 | mmap-experts 的 `file`／`shmem` 計入 cgroup（約 12 GB），cgroup 限額低估風險 | 54G 設定須計入 page cache |
| 🟠 | R4 | 12 GiB swap 已使用，MemAvailable 34 GiB | 切驅動／重啟前留意 |
| 🟠 | R5 | iGPU（KWin 合成）12-13～12-15 發生 97 行 ring timeout／reset／page fault，之後 0；同期 RTX 5080 Xid 8 一次 | 持續觀察；DR-M18-2 的桌面自主化以 iGPU 合成為前提 |
| 🟠 | R6 | `cuda-checkpoint` 無來源（apt 源停用、未安裝），最低驅動需求未驗證 | 先查 NVIDIA 官方文件再決定安裝管道 |
| 🟠 | R7 | Sidecar 非 git repo，無版本控制與還原點 | W1-01 前先 `git init` 或建立備份 |
| 🟡 | R8 | `vainfo` 未安裝、`rocm-smi` 未安裝 | 檢測腳本改用 sysfs；W1-01 比對腳本不要依賴它們 |
| 🟡 | R9 | `.sync/manifest.json` 含 ASCII `/` 的 DR-M18-1 鍵；`592a7d5` 才剛清過巢狀目錄 | 下次 Drive 同步可能再生成巢狀目錄，需於同步前確認 |
| 🟡 | R10 | 580-open 降級需移除 `nvidia-*-595-open`／`590-open` meta 套件；預編譯模組齊全、Secure Boot 關閉，無 DKMS／MOK 風險 | 規劃時列入套件衝突處理 |
| 🟡 | R11 | pi `input:["text"]` 使圖片功能無法使用；omp 雙前綴須實測 | W1-01／W1-02 逐項修正 |
| 🟡 | R12 | ComfyUI unit 名稱版本 0.46.2 與實際 0.47.1 不一致；`ai-comfyui-legacy/next` 為 not-found | 文件對齊 |
| ✅ | — | 無非 loopback listener；廢止埠無占用；Spoke B 17／6／5 註冊正確；R9700 275 W、RTX 5080 300 W 吻合；systemd 259；580-open 有預編譯模組；Secure Boot 關閉；hermes `.env` 無有效付費雲端 LLM 金鑰 | — |

