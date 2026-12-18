# **01｜M18 擴充藍圖：開源 MCP 工具生態整合與 Spoke I 片源工作流銜接**

**建立日期：2026-12-15**

# **一、全站自我創作工作站總體願景與分工架構**

本工作站以「主腦決策、沙盒安全阻隔、子腦領域專業化」為核心設計原則，建立高強健性、可自主擴展的全自動 AI 創作流水線。

* **主大腦（Hub / Hermes Agent）**  
  * 擔任全域中央調度核心，負責自然語言任務的高層次意圖解析與跨 Spoke 依賴性編排。  
  * 建立連續自學習機制，透過 `MEMORY.md`（長期脈絡記錄）、`USER.md`（個人化風格與習慣偏好）以及 `Skills Hub`（動態技能庫）沉澱最佳工程與創作實踐。  
* **沙盒執行與全域閘道（OpenClaw）**  
  * 作為系統對外的安全屏障與傳輸核心，負責 50+ 通訊通道的橋接代理與協調。  
  * 採用 Linux `bwrap`（Bubblewrap）容器化技術實體隔離，結合 `nftables` 嚴格限制網路封包流向，執行所有第三方未受信技能。  
  * 提供精細權限策略配置（Tool Profiles），並藉由標準化 `openclaw-mcp-server` 與主大腦 Hermes 進行低延遲雙向互通。  
* **極致解耦子大腦（Spokes）**  
  * 涵蓋全站創作領域：3D 建模、動畫片源與 LoRA、音訊歌唱、影片二創、視訊夥伴、茶水間互動、RPG 等。  
  * 各領域實施四重隔離機制：獨立 GitHub 程式碼倉庫、獨立 Web App 操作介面、獨立專屬 Discord Bot、獨立 FastMCP 專屬服務命名空間。  
  * 全站 MCP 通訊標準化統一掛載於內部端點 `127.0.0.1:8770`，確保各模組隨插即用且不產生運行期依賴干擾。

# **二、M18 擴充戰場（I-9）：大量開源 GitHub AI Agent／MCP 專案整合與客製化工作台**

除 M18 原定的四大基石戰場（本地 Coding Agent 收斂、`:8082` Sidecar 服務硬化、Hermes/OpenClaw/W2 Guard 安全防護強化、KDE Plasma 6 Wayland 1.7x 複雜多 App 自主操作）之外，正式增闢**第五戰場：開源 GitHub MCP／Agent 工具生態收編與二次客製化 App 工廠**。

## **1\. 優先評測與納入 `:8770` FastMCP 的 2026 頂尖開源 MCP 伺服器清單**

| 分類領域 | MCP 伺服器名稱 | 核心架構與功能描述 | 系統效益與工程定位 |
| :---- | :---- | :---- | :---- |
| **程式開發與知識檢索** | `Context7` | 即時框架官方規格文件與真實案例自動化注入機制。 | 消除本地 27B–35B LLM 因知識截斷所產生的 API 幻覺。 |
| **程式開發與知識檢索** | `codebase-memory-mcp` | 採用高效能 C 語言原生編寫，建立跨專案的本機持久化語意知識圖譜。 | 大幅降低本地 Agent 探索大型多檔案程式碼倉庫的輪詢負擔。 |
| **程式開發與知識檢索** | `Serena` | 基於語意符號的檢索與重構引擎，嚴格落實 Diff-first 補丁紀律。 | 徹底根治全檔 `write` 複寫時容易發生的中斷截斷故障。 |
| **程式開發與知識檢索** | `GitHub MCP Server` | 官方 Go 語言編譯之原生伺服器，直接對接 GitHub API。 | 支援本地 Agent 直接管理 Spoke Repo、Issues、PR 與 CI Actions。 |
| **瀏覽器與自動化** | `Playwright MCP` | 透過讀取 DOM 無障礙樹（Accessibility Tree）進行瀏覽器行為驅動。 | 替代傳統高開銷純截圖操作，大幅節省 VLM token 與視覺延遲。 |
| **瀏覽器與自動化** | `Chrome DevTools MCP` | 支援接管運行中的 Brave / Chromium 實例。 | 提供底層效能分析、前端除錯、網路攔截及自動化驗收能力。 |
| **流程與資料庫** | `n8n-MCP` | 提供可視化工作流引擎接口。 | 使 Hermes 能透過程式化方式檢視、除錯與編排本機自動化流程。 |
| **流程與資料庫** | `MCP Toolbox for Databases` | Google 開源專案，提供多引擎的安全連線池。 | 規範化安全讀寫本機 SQLite、PostgreSQL 及向量資料庫 LanceDB。 |
| **多腦與 3D 創作橋接** | `openclaw-mcp-server` | 將 OpenClaw Gateway 內部驅動能力抽象化為 MCP 協定。 | 讓 Hermes、Pi、OpenCode 與 Claude Code 共享通訊控制權。 |
| **多腦與 3D 創作橋接** | `ClawHub` | 整合 5,700+ 社群開放技能模組庫。 | 強制經 Hermes Skills Hub 靜態掃描與 `bwrap` 隔離後動態引入。 |
| **多腦與 3D 創作橋接** | `MCP for Blender` / `Unity MCP` | 解析 DCC 軟體場景圖譜與運算節點結構。 | 萃取操作原語並深度融合至 Spoke B 的 `/mcp/game` 與 `/mcp/create`。 |

## **2\. 第三方開源工具「二次客製化為本機專屬 App／MCP」標準 SOP**

* **第一步：收編審查（Ingestion & Security Audit）**  
  * 審查原始專案授權條款，確認以 MIT 或 Apache-2.0 等商用友好開源協議為主。  
  * 執行全代碼安全檢驗，強制進行離線相容性測試，確保完全剔除外傳遙測（Telemetry）、私有雲認證與未授權外部網路請求。  
* **第二步：包裝標準化（FastMCP Adaptation）**  
  * 採用 FastMCP 4.x 規範封裝，所有長時或高負載呼叫皆標記 `task=True` 支援非同步排隊與即時進度串流。  
  * 介面出入參完全採用 Pydantic V2 實施強型別驗證；重度消耗 GPU 資源之工具必須對接內部 `gpu-lease` 排他鎖機制；一般計算則包裝進 `bwrap` 沙盒運行。  
* **第三步：前端工作台化（Local Dashboard & Skill Spec）**  
  * 針對高頻使用工具（如媒體攝取、素材標註、Agent 狀態監控），透過輕量 FastAPI 架設微後端，並搭配純前端靜態頁面包裝為專屬 Web App。  
  * 嚴格限制僅監聽本機環回介面 `127.0.0.1`。  
  * 為該工具產生行數嚴格控制在 50 行以內的 `SKILL.md` 規格描述檔，確保 Hermes 與本地 Agent 能以最小上下文迅速調用。

# **三、M18 結案後接續推進：上游獨立子專案 `Spoke I｜Media Vault & Anime Intake Studio`**

排定於 M18 驗收結案並完成實體儲存空間清倉後正式開工。實體位置座落於本地 `/mnt/c/ai_projects/media-intake-studio`，並配置專屬 GitHub 倉庫、Google Drive 備份與 Notebook 記錄，作為全站所有多媒體與動畫創作的上游片源與 2D LoRA 引擎。

## **1\. 雙軌片源攝取與自動化工具鏈（0 VRAM，純 Docker 隔離）**

* **共用雲端抓檔後端**  
  * 採用 **TorBox Standard 方案（\$5/月）**，配置 5 個高速並發處理槽位，支援單檔最高 200 GB、1 Gbps 伺服器級頻寬。  
  * 具備完整 REST API 與 WebDAV 掛載能力；針對公開動畫發布站點設定下載完成即關閉做種，秒釋放槽位資源；嚴格遵守服務 ToS，杜絕無效 keep-alive 輪詢機制。  
* **軌道 A（人類高畫質追番與選片靈感庫）**  
  * 透過 Docker 本機部屬 **AIOStreams** 作為聚合中繼，整合 SeaDex、AnimeTosho、Nyaa 與 NekoBT 源。  
  * 前端串接現代跨平台串流播放器 **Nuvio**，完整支援 `libass` 渲染之高階特效字幕，實現手機、桌上型電腦與電視的多端觀影與靈感收集同步。  
* **軌道 B（AI Agent 全自動抓檔落地管線）**  
  * 採用無頭服務架構：Docker 自架 **Prowlarr** 作為 Headless 動畫索引與 API 發布中介。  
  * 後端連接 **Sonarr**，配置硬性抓檔過濾規則：限定 1080p BDRip 規格、封裝為無硬字幕（Softsub）的 `.mkv` 檔案、內嵌日語原音音軌。  
  * 透過 **RDTClient** 對接 TorBox 滿速下載，直接落盤於 `/mnt/backup6tb/media_vault/01_raw_anime/`。  
  * 部署 **Warpbox** 作為本地 WebDAV 代理中樞，內建 250 RPM 請求限流與本地 SQLite 詮釋資料快取層。

## **2\. 專屬入口、埠號預留與 6TB 儲存契約**

* **本機埠號配置與介面清單**  
  * `127.0.0.1:8792`：Spoke I 專屬 Web App（提供片源入庫控制台、一魚多吃自動拆解排程、LoRA 訓練監控儀表板、四視圖畫廊）。  
  * `127.0.0.1:8770/mcp/media`：FastMCP 全新擴充命名空間，專供主腦 Hermes 執行跨 Spoke 片源檢索與資產排程。  
  * `127.0.0.1:3005`：AIOStreams 串流聚合服務。  
  * `127.0.0.1:9696`：Prowlarr 索引管理服務。  
  * `127.0.0.1:8989`：Sonarr 自動化訂閱核心。  
  * `127.0.0.1:6500`：RDTClient 雲端中繼抓取客端。  
* **專屬 Discord 協作機器人（`#media-intake`）**  
  * 提供快捷調用指令：  
    * `/anime_search`：檢索海內外指定動畫源與版本品質資訊。  
    * `/intake_dissect`：觸發特定動畫的自動入庫與影音分解管線。  
    * `/lora_train`：啟動角色特化 2D LoRA 自動訓練流程。  
    * `/dispatch_character`：跨 Spoke 一鍵派發角色資產包。  
  * 具備聯動派發管線：支援一鍵將標準四視圖模型幀派送給 Spoke B 進行 3D 網格生成、音軌切片派送給 Spoke D 建立專屬聲紋庫、原始影片派發給 Spoke A 進行風格化換角二創。  
* **6TB 空間標準資料夾目錄結構（`/mnt/backup6tb/media_vault/`）**  
  * `01_raw_anime/`：儲存標準高畫質無硬字幕原片 `.mkv`，並配附完整 `media_manifest.json`。  
  * `02_dissected/<anime_id>/`：拆解資產目錄，細分以下子資料夾：  
    * `frames/`：關鍵影格抽取圖檔與去背裁切序列。  
    * `audio_raw/`：依角色切割的人聲音訊軌道與 BGM 分離檔。  
    * `clips/`：動態精華片段與無字幕高張力鏡頭。  
  * `03_lora_studio/`：存放 WD14 / JoyCaption 雙模型自動標註訓練集、設定配置檔與自訓完成之 LoRA 模型權重。  
  * `04_character_cards/`：輸出統一規格之 `Character Card Schema v2-ws` 跨 Spoke 資產交換封裝包。

## **3\. 三階段零干擾落地節奏**

* **階段一：基礎設施整備與靈感庫上線（隨時可先上線，0 VRAM）**  
  * 完成 `/mnt/backup6tb` 實體磁碟整頓清倉，釋出完整存儲空間。  
  * 率先部署 TorBox Standard 雲端中繼，搭設 AIOStreams 與 Nuvio 串流服務，完成人類的高畫質追番與選片靈感庫。  
* **階段二：自動化管線與專屬工作台實作（M18 結案後正式開工）**  
  * 於本地建立 `media-intake-studio` 獨立倉庫。  
  * 容器化部署 Prowlarr \+ Sonarr \+ RDTClient \+ Warpbox 完整攝取工具鏈。  
  * 上線專屬 Web App（`:8792`）、Discord 機器人（`#media-intake`）與 `:8770/mcp/media` 命名空間。  
  * 全面落地「一魚多吃」拆解管線與自動化雙軌 2D LoRA 工坊。  
* **階段三：全站創作飛輪全面合流（生態系串接運營）**  
  * 啟動主腦 Hermes 的跨 Spoke 自動派發能力，自動穩定供料：  
    * 輸送聲紋切片至 **Spoke D**（語音生成與歌唱）。  
    * 輸送特徵四視圖至 **Spoke B**（3D 模型與場景製作）。  
    * 輸送高品質原始影片至 **Spoke A**（影片二創與換角）。  
    * 輸送角色設定與視覺素材至 **Spoke C**、**Spoke E** 與 **Spoke F**（視訊夥伴、互動茶水間、沉浸式 RPG）。  
  * 達成全站素材攝取、模型微調、資產派發至二創發布的自主運作閉環。

