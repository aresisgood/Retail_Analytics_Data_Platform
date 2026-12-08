-- 非商品 seed 的代碼必須全是大寫。
-- staging 已把 StockCode 轉大寫，intermediate 以「完全相同」比對 seed；
-- seed 裡若有人寫了小寫（例如 gift_0001_10），它永遠比對不到，禮券就會悄悄算進營收。
-- singular test：查詢回傳任何列就算失敗。

select
    stock_code
from {{ ref('non_merchandise_stock_codes') }}
where stock_code <> upper(stock_code)
