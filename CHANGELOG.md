# 更新紀錄

每次更新 Bot 都會同步到這個 repo，並在這裡記一筆。較早的功能（PR #2–#11）請看 GitHub 上的 PR 說明。

## 2026-12-03：翻譯會自己變好、PDF 翻譯

### 新功能
- **翻譯記憶**（`translation_memory.json`，不進 repo）：翻過的句子下次直接沿用，不再重翻。
- **AI 自己校對**：本機模型翻完再整份校對一輪（補漏翻、統一人名、修不通順），並把人名／地名整理進影片資料夾的「翻譯詞彙表.txt」，之後的集數照表統一譯名（也可以自己改這個檔）。
- **學你的改法**：你手動改過的 `.zh-TW.srt`，下次做字幕時會被記住，同一句直接用你的版本，校對也不會改掉它。
- **維基百科官方譯名**：做字幕前會用作品名（從檔名猜，或 `--title`／`!sub 作品名`）查 Wikidata 與中文維基百科（CC BY-SA），把「芙莉蓮（フリーレン）」這類台灣官方譯名自動加進詞彙表，每個資料夾只查一次。
- **`pdf_translate.py`**：用 pdf2zh（PDFMathTranslate，裝在 `C:\PDFTranslator\venv`）保留排版把 PDF 翻成繁中，輸出 `-mono.pdf`（只有譯文）與 `-dual.pdf`（對照）；同樣用本機模型（GPU 暫停時改 Google），PDF 旁有「翻譯詞彙表.txt」就照表翻。
- **`!pdf [en|ja|ko]`＋PDF**，以及桌面「翻譯工具」新增「PDF 翻譯」按鈕。

## 2026-12-03：動畫字幕

### 新功能
- **`anime_sub.py`**：影片 → 本機 Whisper（large-v3-turbo，CPU）聽寫對白 → 本機模型翻成台灣繁中（GPU 守護暫停時改 Google，失敗就保留原文）→ 影片旁的「同名.zh-TW.srt」，可加 `--burn` 另存字幕燒進畫面的 mp4。可單獨執行：`python anime_sub.py 影片 [--burn] [--lang ja]`。
- **`!sub [燒錄] [en|ko]`＋影片**：Bot 用同一支程式做字幕並回傳 .srt（燒錄後的影片小於 10 MB 才附上），會共用語音功能已載入的 Whisper 模型。
- **桌面「翻譯工具」新增「動畫字幕」按鈕**：選影片、選要不要燒錄，開一個進度視窗在背景做，完成後自動在檔案總管選取結果。

## 2026-12-02：整合 BallonsTranslator 與 LunaTranslator

### 新功能
- **`!manga [繁中|簡中|英文|日文|韓文]`＋漫畫圖片**：用 BallonsTranslator 無頭模式偵測對話框、OCR、去字並把譯文嵌回圖上（最多 10 張，也能回覆有圖的訊息），預設翻成繁中。偵測／OCR／去字跑在 CPU，翻譯用本機模型；GPU 守護暫停時自動改用 Google 翻譯，不碰顯示卡。Bot 用自己的 `manga_config.json`，不改動桌面版的設定。
- **`!pc 開遊戲翻譯` / `!pc 開漫畫翻譯`**：開啟 LunaTranslator／BallonsTranslator 桌面版（路徑可用環境變數 `LUNA_EXE`、`BALLONS_HOME` 改）。
- **GPU 加速**：BallonsTranslator 改裝 ROCm 版 PyTorch（與 ComfyUI 同版 2.9.1+rocm7.2.1），偵測／OCR／去字改用 RX 9070 XT。`!manga` 在 GPU 空著時用顯示卡＋本機模型，GPU 暫停時改 CPU＋Google。實測 12 頁測試圖：GPU 約 0.6 秒／頁（加啟動約 16 秒）；ROCm 版在 CPU 上約 12 秒／頁，所以只當備援。
- **桌面「翻譯工具.exe」**（`translator_launcher/launcher.cs`）：一個小視窗、兩個按鈕，分別開遊戲翻譯與漫畫翻譯；找不到程式時會請使用者選一次位置並記住；圖示是原創動漫風角色（`translator.ico`）。

## 2026-11-30：自我進化週報的程式升級建議

### 新功能
- **`!ab [temp=0,0.8] [think=on,off] [top_p=…] 問題`**：提示詞沙盒，同一個問題用不同參數（或用 `|||` 分隔的不同寫法）各跑一次，最多 4 組，回覆各組答案與秒數／tok/s／字數比較圖。
- **`!tpl` 提示詞範本庫**：內建摘要、翻譯、解釋、生圖範本，`!tpl 名稱 內容` 套用後交給 AI 回答；擁有者可 `!tpl add/del`。範本存在 `prompt_templates.json`。
- **`!think on/off`**（限擁有者）：切換 Qwen3 思考模式，重啟後回到模型預設。
- **`!hf` 附圖**：附上參考圖時，先把圖＋描述整理成結構化英文提示詞（Subject / Edit / Style / Composition / Lighting / Details）並貼出來，再生圖；Claude 不能用時改用本機視覺模型整理。
- **`calculator` 工具沙盒**：本機模型可以安全地精確計算算式；只接受數字、運算子與白名單數學函式，無法執行任何其他程式。
- **👍/👎 回饋**：一般 AI 回答會附上 👍/👎，使用者按下的結果記錄在 `evolve/feedback.jsonl`；每日自我學習會優先針對 👎 的回答找改進技巧。

### 改進
- **工具呼叫 JSON 修復**：模型寫錯工具參數（程式碼區塊、單引號、尾逗號、前後多餘文字）會自動修復；修不好或欄位名稱錯誤時會請模型重送，不再默默失敗。單一參數工具傳 JSON 時也不會再把整串 JSON 當成關鍵字。
- **先推理再呼叫工具**：系統提示詞要求每次呼叫工具前先說明為什麼選這個工具、要給什麼參數。
- **工具呼叫統計**：記錄每次呼叫的工具、成功與否、耗時（`evolve/tools.jsonl`），週報和 `!evolve stats` 會列出次數、成功率、平均耗時、格式錯誤與選錯工具次數，以及 👍/👎 統計。
- **新模型檢查**：每日學習時查看 Ollama 官方庫最新上架的視覺模型，挑出能整個放進顯存（留 2 GB）的版本，列在週報讓擁有者決定，不會自動更換。

## 2026-11-27：同步電腦上正在跑的版本

### 新功能
- **`!hf [schnell|krea|qwen] 描述`**（限擁有者）：Claude 先寫英文提示詞，再用 Hugging Face 免費 Space 生圖，不佔本機 GPU。schnell 快速（預設）、krea 寫實質感、qwen 適合圖中有文字。
- **長時間運行自我檢查 `!selfcheck`**：Bot 連續運行約 6 小時會自動檢查日誌與健康狀態，發現問題時請 Claude 擬修補並私訊擁有者，擁有者用 `!selfcheck apply` 才會套用（`run` 立即檢查、`drop` 放棄）。
- **`!quiz 作業 [科目] [題數]`**：用 `reference_docs/作業` 裡的作業，以及老師模式出過的回家作業原題出題。
- **Claude 長效登入**：Bot 呼叫 Claude 時改用 `CLAUDE_CODE_OAUTH_TOKEN`（`claude setup-token` 產生，約一年），不再受桌面版登入過期影響。到期前 14/7/3/1 天與過期後每天私訊提醒。
  - 新增 `renew_claude_token.cmd`／`.ps1`：雙擊後登入、自動存 token 並重啟 Bot。

### 改進
- **本機模型**：模型清單加入 `qwen3.6:27b` 與本機建置的 `qwen3.6:27b-q3`（16K 上下文，約 13.7 GB），目前預設使用後者。
- **每日自我學習**：開機／重啟當下不立刻學習，避免一開機就載入大模型。
- **GPU 守護**（取代 PR #13）：使用率門檻改為 55%，且要持續超過 10 秒才暫停，忽略瞬間峰值。
- **語音頻道**：加入語音頻道逾時（網路不穩）時改為回覆提示，不再讓指令直接出錯。

### 其他
- `.gitignore` 加入 `selfcheck/`、`claude_token_state.json`、`*.Modelfile.bak`，避免上傳狀態檔與備份。

## 2026-10-17：每日自我進化（PR #12）
- 每天上網學新技巧並自我測試，每週產出報告；`!evolve` 看狀態、`!evolve run` 立即學習、`!evolve report` 看週報、`!evolve undo` 退回上一版。
