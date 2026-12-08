# 來源資料集實測（Source Profile）

- 量測日期：2026-11-04
- 檔案：`online_retail_II.xlsx`，43.5 MB，sha256 `bcbe73b35f5b7babf197fb0cb983a11f5d9ff929078d4aa53d171b1f2df2e980`
- 用途：回填 [spec.md](spec.md) 中「待驗證」的項目，並作為來源模擬器、staging 與拒絕規則的設計依據。
- **這裡的數字只用於設計，不得寫進 README。** README 中的數字只能來自 Run Summary。

## 1. 結構

| 項目 | 實測 |
|---|---|
| 工作表 | `Year 2009-2010`（525,461 列）、`Year 2010-2011`（541,910 列） |
| 表頭（兩表相同、順序相同） | `Invoice, StockCode, Description, Quantity, InvoiceDate, Price, Customer ID, Country`，與 spec 預期的 schema 一致 |
| xlsx 原始列數 | 1,067,371 |
| **兩表重疊** | 2010-12-01 至 2010-12-09 的資料同時出現在兩個工作表中，兩邊各 22,523 列，內容完全相同（以列的多重集合比對） |
| 去除重疊後 | 1,044,848 列 |
| 日期範圍 | 2009-12-01 07:45 → 2011-12-09 12:50 |
| 有交易的日期 | 604 天（日曆共 739 天）；每日 279–7,756 列，中位數 1,566 |
| 不完整期間 | 2011-12 只到 12/9。2009-12 從 12/1 開始，是完整月 |
| 星期 | 幾乎沒有星期六（只有 2009-12-05 一天）；營業時段為 06–21 時；秒數都是 0 |
| 不重複數量 | 53,628 張發票、5,305 個 StockCode、5,942 位客戶、43 個國家 |

## 2. 型別陷阱（影響來源模擬器）

- `Invoice` 和 `StockCode` 在 xlsx 中混有 int 與 str 兩種型別。例如 `85048` 是數字，`79323P` 是字串。
- `Customer ID` 在 xlsx 中是整數，但 pandas 遇到空值會把整欄轉成 float，寫出 CSV 時就會變成 `13085.0`。這是工具造成的副作用，不是來源資料本身的樣子。
- `Description` 有 4 列是純數字，例如 `21494`。
- gift voucher 的描述含有 U+FFFD（`�G30.00`，原本應該是 £）。來源本身編碼已經遺失，保持原樣。

## 3. 髒資料分布（以去除重疊後的 1,044,848 列計算）

| 情況 | 列數 | 對應規則與備註 |
|---|---:|---|
| Invoice 以 C 開頭 | 19,165 | 其中 19,164 列數量為負。只有 1 列數量為正（`C496350`, `M`, qty 1），而它會先被 `NON_MERCHANDISE` 攔下，所以 C 發票的 `INVALID_QUANTITY` 在真實資料中**幾乎不會出現**，必須靠 fixture 測試 |
| Invoice 以 A 開頭 | 6 | 都是 `StockCode = B`、`Adjust bad debt`，價格有正有負（−53,594.36 等）。所有負價格都在這 6 列 |
| 非 C 發票且數量 ≤ 0 | 3,393 | **全部單價為 0**。描述多為 `check`、`damages`、`damaged`、`?`、`missing`、`smashed`、`thrown away`，看起來是庫存調整而不是銷售 → `INVALID_QUANTITY` |
| 非 C 發票且單價 ≤ 0 | 6,029 | 包含上一列的 3,393 列，以及 A 發票 |
| Description 為空 | 4,275 | |
| Customer ID 為空 | 235,287（22.5%） | `MISSING_CUSTOMER` 標記（ADR 0006） |
| 所有來源欄位完全重複（扣掉第一次出現） | 11,812 | `DUPLICATE_RECORD`。注意：若沒有先處理兩表重疊，會再多出約 22,523 列假重複 |
| Description 前後有空白 | 208,682 | staging 做 trim |
| 一張發票跨多天／多位客戶／多個國家 | 0 / 0 / 0 | 發票層級的屬性一致，可以放心以發票彙總 |

### StockCode 格式

- 標準格式為 5 碼數字加上 0–2 個字母，涵蓋絕大多數列。
- 有 173 個代碼含小寫字母，例如 `85123a`。其中 172 個在資料中也有大寫版本，例如 `85123A`。**已決定在 staging 轉大寫**（Ticket 05，見 [spec.md](spec.md) 的 staging），dim_product 以大寫代碼為粒度。
- 有 1 個代碼尾端帶空白：`'47503J '`。

### 非商品代碼候選（給 seed 用，由作者決定最終清單）

| 代碼 | 列數 | 描述 | 建議 |
|---|---:|---|---|
| `POST` | 2,086 | POSTAGE | 非商品 |
| `DOT` | 1,425 | DOTCOM POSTAGE | 非商品 |
| `M`、`m` | 1,398 + 5 | Manual | 非商品（包含多筆上萬元的手動調整與沖回） |
| `C2`、`C3` | 277 + 1 | CARRIAGE | 非商品 |
| `D` | 173 | Discount | 非商品 |
| `S` | 102 | SAMPLES | 非商品 |
| `BANK CHARGES` | 100 | Bank Charges | 非商品 |
| `ADJUST`、`ADJUST2` | 67 + 3 | Adjustment by … | 非商品 |
| `AMAZONFEE` | 36 | AMAZON FEE | 非商品（單價常超過 1 萬，若未排除會嚴重扭曲 AOV） |
| `B` | 6 | Adjust bad debt | 非商品 |
| `CRUK` | 16 | CRUK Commission | 非商品 |
| `TEST001`、`TEST002` | 15 + 2 | This is a test product. | 非商品 |
| `gift_0001_*`、`GIFT` | 約 100 | Gift Voucher | **待決定**：禮券是預收款，不是商品營收 |
| `DCGS*`、`PADS`、`SP1002` | 少量 | 實際商品名稱（如 GIRLS PARTY BAG） | 視為商品 |

## 4. 對設計的影響

1. **來源模擬器必須處理工作表重疊**：每個日期只能從一個工作表取資料，否則每日批次檔會多出 22,523 列假重複。這屬於「組裝來源」，不算清理。**決定（2026-11-04）：重疊的日期一律取 `Year 2010-2011`**，也就是「後面的工作表優先」。
2. **來源模擬器要原樣寫出儲存格的值**：不要讓 pandas 把 `Customer ID` 轉成 float。spec 中 staging「把浮點字串正規化為整數字串」的規則就改為防禦性處理，不再是主要情境。
3. **真實資料中不會出現、只能靠 fixture 覆蓋的規則**：
   - C 發票數量非負 → `INVALID_QUANTITY`
   - `INVALID_DATE`：InvoiceDate 全部可解析
   - `MISSING_INVOICE`、`MISSING_STOCK_CODE`：都沒有空值
   - `SCHEMA_MISMATCH`
4. **取消對應（ADR 0004）的現象**：有大額訂單在同一天 10–20 分鐘內就被整張取消。例如 `581483`／`C581484` qty 80,995，`541431`／`C541433` qty 74,215。這類「同日取消」與晚到取消是不同情境，W2 驗證 ADR 0004 時要分開計算。
5. **檔期與時段分析**：星期六幾乎沒有交易，分析時不能把它解讀成「星期六業績差」，應該說明是「星期六不營業」。
