# M18-INFRA-FINAL 報告：zram 16G、`cuda-checkpoint` 基礎驗證、W1-01b 救援正文抽檢

- 日期：2026-12-19　執行：Claude Code（Sonnet 5.5）  
- 最終狀態：引擎 `iq3s`、`D8B_CHECK=ALL_OK`、zram0 \= 16G。  
- 未動：`ai.slice`、ComfyUI `9G`／`--cache-none`、三引擎參數、Plan B、`stream_guard.py`。全程未對 ComfyUI 執行任何 `cuda-checkpoint` 操作。  
- 證據：`reports/evidence_m18_infra_final/`

## 1\. `W1-01b` 救援正文抽檢

舊證據只存前 120 字元，所以在 5080 閒置時 `engine-switch fast` 單跑 1 筆（五人座位題、`budget=512`、`temperature=0`），完整存於 `rescue_fast_budget512.json`，隨即切回 `iq3s`。reasoning 512 tokens／1253 字元、content 5180 字元、36.7 s，長度與 W1-01b 相同。

**結論：content 是完整展開的解法，沒有混入未完推理。**

| 檢查 | 結果 |
| :---- | :---- |
| 答案正確性（暴力枚舉 120 種排列） | 正確：恰好 2 解 `EDBAC`、`DEBAC`，與正文一致 |
| 猶豫／回頭用語（wait、hmm、let me、actually、recheck） | 0 次 |
| 重複行（長度 \> 25 字元，共 85 行） | 11 種各出現 2 次，都是不同分支的對稱推導或兩個解的驗算清單，不是迴圈 |
| 結構 | 條件整理 → 依 Ann 位置分 3 案 → 2 解逐條驗證 → 最終清單 |

關鍵摘錄：開頭「Based on the constraints provided, let's deduce the valid seating arrangements step-by-step.」；結尾「There are **2** valid seating orders.」。

需要知道的一點：content **有從頭重推一次**（沒有接續被截斷的思考），長度是不設預算對照（2044 字元）的 2.5 倍。

**是否微調救援提示詞：本輪建議不改。** 現行提示詞已寫「Now output ONLY the final answer or the tool call, with no further deliberation.」。救援時思考是關閉的，content 是模型唯一能推導的地方；要求「不要重演推導」可能省時間，但也可能讓答案變錯。題目本身又要求逐一驗證。樣本只有 1 題 1 次，若日後要改，需多題比較正確率後再決定。

## 2\. `zram` 8G → 16G

- 管理方式：`systemd-zram-generator` 1.2.1，設定檔 `/etc/systemd/zram-generator.conf`。只改 `zram-size = 8192` → `16384`；`zstd`、priority 100、`/swap.img`（8G）不變。  
- 快照：`/mnt/c/ai_tools/infra_final_bak_20261219/`（含 `SHA256SUMS.txt`）。  
- 腳本：`scripts/m18_infra_zram_16g.sh [--dry-run] [--rollback]`，經 `asudo` 執行，Justin 不需手動操作。  
- **免重開機**即時生效。開機持久化靠同一設定檔，**本輪沒有重開機驗證**。

| 項目 | 套用前 | 套用後 |
| :---- | :---- | :---- |
| `zramctl` DISKSIZE | 8G（zstd） | **16G**（zstd） |
| `free -h` Swap total | 15Gi | **23Gi** |
| Swap used | 4.3Gi | 474Mi（zram 約 3.8G 已隨 swapoff 搬回 RAM） |
| Mem used／available | 20Gi／41Gi | 23Gi／38Gi |

- **第一次套用失敗（腳本 bug）**：擴容本身成功，但驗證式用空白比對 `/proc/swaps`（實際是 tab），觸發還原；舊還原邏輯只改回設定檔，裝置仍是 16G（設定與實際不一致）。已修正比對式，並讓還原一律重建裝置。紀錄：`zram_first_attempt_failed.txt`。  
- 修正後依序 rollback → apply → rollback → apply，4 次皆 `rc=0`，大小、設定檔、priority 都正確（`zram_apply_rollback_apply.txt`）。往復時 zram 是空的；「有資料時 swapoff」只在第一次套用發生過（約 3.8G）。  
- 失敗自動還原的新版路徑沒有再被觸發，**未實測**。  
- 回滾：`sudo -n /usr/local/sbin/asudo -- bash /mnt/c/ai_projects/agent-autonomy-lab/scripts/m18_infra_zram_16g.sh --rollback`（已套用狀態下的 dry-run：`zram_rollback_dryrun.txt`）。  
- 16G 是未壓縮容量上限，不是預先佔用的 RAM；實際佔用看壓縮率（套用前 3.4G 資料壓成約 850M）。

## 3\. `cuda-checkpoint`

### 安裝

- 來源：`NVIDIA/cuda-checkpoint` commit `ffac063f`，`bin/x86_64_Linux/cuda-checkpoint`。  
- 校驗：官方 repo **沒有公布 SHA256**；改用 git blob SHA1 `2a9d33b4…` 與 GitHub tree API 比對一致，另記錄 SHA256 `707fa7f54136824d6c1d6dd724b9b1717610f831033c00d06da474de363a06db`。  
- 安裝：`/usr/local/bin/cuda-checkpoint`；來源副本 `/mnt/c/ai_tools/cuda-checkpoint/`。`--help` 回報 `Version 580.196.07`，與驅動一致。  
- 移除：`sudo -n /usr/local/sbin/asudo -- rm /usr/local/bin/cuda-checkpoint`。

### 往復實測

`gpu-lease run --class BATCH --tag ckpt-probe -- bash scripts/m18_infra_ckpt_roundtrip.sh <輸出目錄>`（測試程式 `tests/cuda_checkpoint/ckpt_probe.cu`：256 MiB VRAM、每次心跳做 GPU kernel 比對＋完整讀回比對＋裝置端計數器）。

| 狀態 | 該程序 VRAM | 整卡 used | 程序 VmRSS | 心跳 |
| :---- | ----: | ----: | ----: | :---- |
| running | 518 MiB | 808 MiB | 398,060 kB | 持續 |
| locked | 518 MiB | 808 MiB | 398,180 kB | 停 |
| checkpointed | **無** | 285 MiB | 882,920 kB | 3 秒內 0 次 |
| restore＋unlock 後 | 518 MiB | 808 MiB | 398,212 kB | 恢復 |

- 顯式 `lock → checkpoint → restore → unlock` 1 輪、`--toggle` 往返 3 輪，共 4 次往復全部成功。  
- 13 次心跳 `gpu_bad=0`、`host_bad=0`，buffer 雜湊只有 1 種值，裝置端計數器連續，程序 `exit 0`：**資料 100% 一致、無崩潰**。  
- 耗時（518 MiB）：checkpoint 約 0.15 s、restore 0.16–0.37 s。  
- 限制：單一小程序、單 GPU、只有 `cudaMalloc` 裝置記憶體；沒有測 CUDA array、IPC、多執行緒進行中的 kernel，也沒有測 PyTorch／ComfyUI。

### Wave 2 設計限制備忘（`gpu-lease v2`）

1. **凍結的 VRAM 會搬進程序的主機記憶體。** 實測 VmRSS 增加約 485,000 kB（約 474 MiB），對應釋放的 VRAM（程序 518 MiB）。推算（未實測）：凍結 ComfyUI 約 14 GB VRAM，會記到 `ai-comfyui` cgroup，超過 `MemoryHigh=9G` 而觸發節流、回收到 zram（現 16G）甚至 `/swap.img`。凍結前需暫調 `MemoryHigh`（同時檢查 `ai.slice` 54G 餘量），否則退回 `cgroup.kill`。  
2. **不支援 CUDA UVM（managed memory）**，也不支援以 `cuMemExportToShareableHandle()` 建立的 IPC 記憶體；出錯時工具不保證程序維持可用狀態。依據是官方 README，**本輪未實測**。導入前要先確認目標程序是否用到，且保留「失敗就 kill」的後路。  
3. `checkpoint` 後程序仍活著，CUDA 呼叫會卡住；排程器需自行處理逾時與 `restore` 失敗。

## 4\. 仍未結案

- **32K 內併發 decode 47.7 → 50 tok/s（Plan B：CCD 隔離）：`OPEN（暫緩）`**。本工單沒有處理，也沒有重測。

## H3 對接點

H3 程式、資料庫、ComfyUI 設定都沒改。影響只有系統層 zram 上限變大。`cuda-checkpoint` 目前只是已驗證的工具，沒有接進任何排程；H3 渲染行程不會被凍結。