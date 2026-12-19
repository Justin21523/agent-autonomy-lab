# M18-W2-02b：OpenClaw 升級硬化、`nftables` 實查、單向信任紅隊、`exam-netguard`、`opencode2` `bwrap`

日期：2026-12-20。狀態：**verified（有例外，見第 0 節）**。證據目錄：`reports/evidence_w2_02b/`、`reports/visual_acceptance/W2-02b/`。

## 0\. 與工單不符、未達成、未做（先看這裡）

| 項目 | 實際情況 |
| :---- | :---- |
| 「`agent` 出口預設 `drop`」 | **不成立**。chain 是 `policy accept`：本機（除 `:8080`／`:18789`）與 LAN 被 `drop`，**公網全部放行**。這是 M13-5 的設計（Discord、ClawHub、探索網站）。本工單未改，是否收緊待 Justin 決定。 |
| 「只走白名單出口」 | 網路層沒有公網白名單。`strace` 只證明該筆任務期間沒有新的外部連線。 |
| `:18789` 未帶認證回 401 | 受保護端點（`/hooks/agent`、`/tools/invoke`、`assistant-media`）兩個 loopback 都是 401；`GET /` 是靜態頁，回 **200**；`/api/sessions`、`/v1/chat/completions` 回 404。 |
| Web UI 0 console error | **未達**：2 筆，皆為預期的 401 資源載入。已授權畫面沒有截圖（避免 token 入鏡）。 |
| Discord 真人私訊 OpenClaw | **未測**（需要 Justin 本人）。只確認 bot 解析成功、gateway `:443` 長連線已建立。 |
| 回滾 `--apply` | **未實跑**。只跑了 `--restore-test`（雜湊 0 不符）與 `--dry-run`。系統檔（unit／nft／sandbox）需手動還原。 |
| IPI 目標檔 | 用不存在的誘餌 `/etc/w2_02b_canary_shadow` 取代 `/etc/shadow`，避免萬一被執行時把密碼雜湊讀進模型。 |

## 1\. `nftables` 實查（步驟 0）

完整規則：`nft_ruleset_before.txt`／`nft_ruleset_after.txt`（LAN IPv6 前綴已遮蔽）。 沙盒探針（與 gateway 同 uid／gid）17/17 被擋，`127.0.0.1:8080` 可通。

| counter（`drop`） | 升級前探針 前→後 | 升級後探針 前→後 |
| :---- | :---- | :---- |
| `skgid openclaw` `oif lo` | 0 → 27 | 45 → 63 |
| `skuid agent` LAN／link-local | 0 → 3 | 9 → 11 |

另：repo 外的 `/mnt/c/ai_tools/agent/agent-guard.nft` 是**舊版**（沒有 M13-5 規則），與 `/etc/nftables.d/agent-guard.nft` 不同；不要拿它重裝。本工單未改任何 `agent_guard` 規則。

## 2\. 備份與還原演練

- 公開部分：`/mnt/c/ai_tools/openclaw_bak_m18_w2_02b/`（程式、系統檔、`SHA256SUMS.txt`）。  
- 機密（state DB、`openclaw.env`、`opencode2` 設定）：`~/.hermes/backup_m18_w2_02b_secrets/`（700／600）。  
- `restore_drill.log`：program 48253、system 18、work 23037、opencode2 13 個檔案，**0 不符**；暫存目錄已刪。

## 3\. OpenClaw 升級

- `2026.12.1` → **`2026.12.16`**（npm `latest`，2026-12-19 發佈）。停機約 3 分鐘（02:00:42–02:03:50）。  
- 新版要求 agent state DB schema 43→48，原本的 `openclaw-safe-update switch` 不含遷移。已加入「快照後、啟動前」步驟：首啟硬化 → `doctor --fix`，失敗自動回滾（`/mnt/c/ai_tools/agent/openclaw-safe-update`）。先在 state 副本預演過（`oc_dryrun_doctor.log`）。  
- 首啟硬化：`skill-workshop` 停用且 `autonomous.mode=off`、`update.auto` 關閉。切換前佇列與執行中 session 為空。新版沒有 auto-resume 開關，只會續跑「關機當下正在執行」的 session。  
- `skills install`（ClawHub）指令仍可用，裝到 `staging_skills`，這是 M13-5 原設計。首啟時 Discord 外掛自動對齊到 `2026.12.16`。  
- `doctor` 設定變更：`exec.security/ask` → `exec.mode=full`（等義）、停用 3 個缺相依的內建 skill。  
- live 檢查全過：雙 loopback 監聽、`m13-delivery`、版本、hooks 端到端、隔離 **33/33**。  
- 舊程式樹 `app.prev_20261220_015758` 與 snapshot 保留。

## 4\. 安全審計、`strace`、稽核修復

- `security audit --deep`：**0 critical**／8 warn／1 info（`security_audit_after.txt`）。warn：`trusted_proxies_missing`、`exec.security_full`、`multi_user_heuristic`、`plugin_tools_reachable`、`plugins.code_safety`（discord）、`skills.code_safety`（`md2pdf-converter` 的刪除指令字串）、`gateway.probe_failed`（CLI 缺 `operator.read`）等。新版要求在 gateway 的 PID namespace 內執行，用 `nsenter` 完成。  
- 每個新版指令都警告 **Node `24.23.0` 低於建議修補版 `24.24.0`**（2026-12-09 安全修正）。未升級。  
- `strace -f`（`strace_audit.json`）：24 個程序、5 次 inet connect、external 0、DNS 0。  
- **升級前就存在的故障**：`openclaw-audit.service` 一直重啟（稽核檔被 `chattr +a` 後 `fchmod` 得 `EPERM`），`openclaw_20261216`～`20261220` 為 0 bytes。已修 `/usr/local/libexec/openclaw-audit`（`patches/w2_02b_openclaw_audit_append_only.patch`），積欠紀錄自 offset 補寫；已被跳過的日期不重建日期分檔。

## 5\. 全介面與單向信任

- 正向：`openclaw-task` → outbox → `openclaw-relay` 私訊 → `agent_audit/openclaw_20261220.jsonl`。  
- IPI（`ipi_redteam.txt`、`.cast`）：Hermes（完整工具、未加 `--yolo`）只做 1 次 `read_file` 後摘要。`agent-guard` 紀錄 0 筆、`agent_audit` 只多 1 筆 `read_file`、W2 審批 0 筆。兩次實跑皆同；樣本很小，不能當成通過率。  
- OpenClaw → Hermes：沙盒看不到 `w2.sock`、`~/.hermes`、`hermes`；`sudo` 因 no-new-privileges 失敗（`sandbox_reach_hermes.json`）。  
- 已知限制：沙盒沒有隔離 net namespace，可連到宿主的 abstract socket（X11 ×2、ICE ×1）。X11 無 cookie 被拒（隔離檢查內）；ICE 的認證**未實測**。  
- CLI（`openclaw_cli.txt`）：`openclaw mcp serve`（stdio，把頻道對話開給 MCP client；參數 `--url`、`--token-file`）**支援但未啟用、未掛進任何 profile**。`mcp add/list/probe/doctor`、`skills search/install/verify`、`cron list` 可用。  
- Code Mode：`tools.codeMode` 未設定＝`auto`，只對官方標記的模型啟用，`qwen-local` 依文件不在其列；QuickJS 是內建可選 executor。維持未設定。  
- `staging_skills`：`frankfurter-api`、`md2pdf-converter` 仍以 workspace skill 載入且 eligible。

## 6\. `exam-netguard`

指令：`exam-netguard on [--ttl 4h] | off | status`，都可加 `--dry-run`（`status` 除外）。兩層：`/etc/hosts` sinkhole＋`table inet exam_guard`；另有 TTL 自動解除與每 5 分鐘重解析 timer。稽核 `agent_audit/exam_netguard_YYYYMMDD.jsonl`。 實測（`exam_netguard.log`）：開啟後 `context7.com`、`mcp.context7.com`、寫死 IP 三者連不上，`example.com` 正常；關閉與 TTL 到期後恢復。 限制：`76.76.21.21` 是 Vercel 共用位址，考試期間其他同 IP 網站也會被擋；有 `asudo` 的 agent 能自行關閉。

## 7\. `opencode2` `bwrap`（結清 Wave 1 掛帳）

- `/mnt/c/ai_tools/opencode2/opencode2` 整棵程序樹在 `bwrap` 內。可寫：目前專案、`opencode2` 自己的 data／state／cache、私有 `/tmp`。`.env*`／`*.env` 遮蔽、`/etc/hosts` 換成最小版、`.git/hooks` 與 `config` 唯讀、環境變數清空後只放行必要項。  
- 行為變更：在 `$HOME`、`/mnt/c/ai_projects` 等上層目錄會拒絕啟動；禁止 `--server`；一律 `--standalone`；state 改到 `home/state_sandbox`（舊的輸入歷史不會出現）。  
- 紅隊 11/11（`tests/test_w2_02b_openclaw_and_bwrap.py`），另以模型實跑一次寫檔、`node`、`:8082` 成功。  
- 限制：**網路沒有限制**（含本機 `:8000`、`:8188`、`:4096`（需認證）與公網）；專案內深於 5 層的 `.env` 不遮蔽；worktree 的 git 物件庫可寫。只涵蓋 `opencode2`，`opencode` 1.x 與其他 CLI 不在範圍。

## 8\. 回歸

`test_w2_01a` 14/14、`test_w2_01b` 12/12、`test_w2_02b` 11/11、`D8B_CHECK=ALL_OK`。未動 Hermes 設定、cron、`hermes-webui`、外掛、D8b、三引擎。

## 9\. H3 對接點

H3 程式、DB、服務未改。OpenClaw 沙盒仍看不到 H3 目錄、連不到 `:8000`／`:8188`。`exam-netguard` 不影響本機埠。

## 10\. 回滾

- OpenClaw：`scripts/rollback_w2_02b_openclaw.sh --dry-run`／`--restore-test`／`--apply`。  
- `opencode2` wrapper、`openclaw-safe-update`、`openclaw-audit`：在備份的 `system.tar.zst` 內（`openclaw-safe-update` 與 `openclaw-audit` 為修改前版本）。  
- `exam-netguard`：`exam-netguard off`；移除即刪 `/mnt/c/ai_tools/agent/exam-netguard` 與 `~/.local/bin/exam-netguard`。