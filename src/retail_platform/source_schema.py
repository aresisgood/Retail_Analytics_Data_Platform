"""來源 schema：每日批次檔的表頭。Loader 與來源模擬器共用這一份定義。

放在獨立模組，是為了讓 Loader 不必 import 來源模擬器（模擬器依賴 openpyxl，
那是一次性工具的依賴，不該進入 Pipeline 執行環境）。
"""

SOURCE_HEADER = [
    "Invoice",
    "StockCode",
    "Description",
    "Quantity",
    "InvoiceDate",
    "Price",
    "Customer ID",
    "Country",
]
