# 第三方元件

[English](THIRD_PARTY_NOTICES.md) · **繁體中文** · [專案首頁](README.zh-TW.md)

專案根目錄的 MIT 授權適用於 MetaVirome 原創程式碼。第三方元件各自沿用原有的授權條款。

## DeePhage

[上游儲存庫](https://github.com/shufangwu/DeePhage) 標示採用 LGPL 第 3 版。MetaVirome 的 `MetaVirome/lifestyle_prediction/deephage.py` 提供 Python 轉接程式，並在 `deephage_models/` 收錄四個原始 HDF5 權重檔。原始碼與 wheel 套件均包含轉接程式、出處說明、模型清單和 SHA-256 清單。衍生實作與權重不在 MetaVirome 的 MIT 授權範圍內。請參閱 [LGPL v3](LICENSE-LGPL-3.0.txt) 和 [GPL v3](LICENSE-GPL-3.0.txt)。

重新散布前，請確認上游版本、檔案來源及權重是否另有授權條款。校驗碼僅能確認檔案與隨附清單一致。

## 外部軟體與資料

Conda 規格列出需要安裝的軟體。工具環境與參考資料庫須另行下載。重新散布任何第三方二進位檔、參考資料壓縮檔或衍生資料庫套件之前，請查閱上游條款與引用要求。來源列於[安裝指南](docs/INSTALL.zh-TW.md)。
