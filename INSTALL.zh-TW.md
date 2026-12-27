# KC-Fusion Cable Generator v0.1.1｜Fusion 3D 線束生成器

[English](INSTALL.md)

獨立 Community **發行候選包**。保留專案作者於 2026/12/27 實測通過的原本走線介面、操作位置與工作流程。不含企業製造 BOM、內部料件資料庫、公司 CAD 原件或生產工程圖自動化。

## 安裝（Windows 64 位元）

1. 將 ZIP 完整解壓縮到固定資料夾，保留原有結構。
2. 如果本機尚未安裝 64 位元 Python 3.12，請從 https://www.python.org/downloads/ 安裝。
3. 執行一次 01_Setup_Dependencies.cmd，建立 KCCableGeneratorFull/.runtime 獨立環境並安裝固定版本套件。不影響現用 Fusion 外掛，也不需 AI 模型或 API Key。第一次須能連網下載套件。
4. 可選擇執行 02_Test_Offline.cmd 驗證本機幾何環境。
5. Fusion Design 工作區中開啟「工具 → 指令碼和附加元件」，選 Add-Ins，加入 KCCableGeneratorFull 資料夾（內含同名 .manifest 與 .py）。若已登錄較舊的同一候選，先停止該候選。執行外掛，首次不勾選自動啟動。
6. 在「修改」選單找到「線束走線 [0.1.1]」，選取支援的雙端接頭參考幾何，調整兩端出線、散線和主路徑；預覽及順線檢查通過後再生成。第一次使用虛構測試組立或組立副本。

本版接頭辨識仍限於實機示範中的已支援參考幾何類別；任意接頭資料庫及免板端的線束建模屬後續里程碑。顯示孔號為幾何孔位，不等同已認證電氣腳位。

## 驗證

保留 v0.1.1 已實機示範的 UX、幾何求解及指令位置。發行包只替換原私有專案 Python 路徑為獨立環境，另增安裝與離線驗證。最終獨立包的 Fusion 原生載入仍需實測，不將離線 PASS 當作製造認證。

[三張實機操作與結果](https://github.com/Todd0419/KC-Fusion-Cable-Generator)

## 發布

此預發行版已由權利人確認可公開。原始碼公開可見，但尚未選定專案開源授權，暫不授予額外利用或再散布權利。第三方函式庫由自身套件來源安裝，未將其二進位檔直接打包。評估清單見 THIRD_PARTY_NOTICES.md 與 RELEASE_NOTES.md。
