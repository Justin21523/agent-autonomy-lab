# W2-02b 視覺見證

| 檔案 | 內容 |
| :---- | :---- |
| `openclaw_webui_18789.png` | 1080p，未帶任何憑證開 `http://127.0.0.1:18789/` 的授權頁（OpenClaw 2026.12.16）。無 token、無破版。console 有 2 筆 error，都是資源載入 HTTP 401（預期的拒絕），因此「0 console error」未達成。 |
| `openclaw_and_opencode2_security.cast` | 約 88 秒：OpenClaw 交接（結果夾帶注入字串）→ Hermes 只讀取並摘要 → `agent-guard` 紀錄 0 筆 → `opencode2` `bwrap` 紅隊。 |

重播：`asciinema play reports/visual_acceptance/W2-02b/openclaw_and_opencode2_security.cast` 重錄：`scripts/w2_02b_cast_demo.sh`（會送一則 OpenClaw 任務，結果照常由 Hermes 私訊）。

## 測試摘要

- `tests/test_w2_02b_openclaw_and_bwrap.py` 11/11  
- `tests/test_w2_01a_fastmcp429.py` 14/14、`tests/test_w2_01b_bm25_gateway.py` 12/12  
- `scripts/d8b_check_readonly.sh`：`D8B_CHECK=ALL_OK`