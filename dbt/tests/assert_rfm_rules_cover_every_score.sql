-- RFM 分群規則（seed rfm_segment_rules）必須涵蓋全部 5 × 5 × 5 = 125 種分數組合。
-- 有人改 seed 時若留下空隙，落在空隙裡的客戶會沒有分群；這個測試在改壞的當下就失敗，
-- 而不是等到真實資料剛好出現那種組合。重疊沒關係：mart 取 priority 最小的那條。
-- singular test：查詢回傳任何列（= 沒有規則涵蓋的組合）就算失敗。

with scores as (

    select 1 as score union all
    select 2 union all
    select 3 union all
    select 4 union all
    select 5

),

every_combination as (

    select
        r.score as r_score,
        f.score as f_score,
        m.score as m_score
    from scores as r
    cross join scores as f
    cross join scores as m

),

-- 先用 INNER JOIN 找出有被任一規則涵蓋的組合，再用等號 LEFT JOIN 找缺漏：
-- 避免在 WHERE NOT EXISTS 內放純範圍條件（BigQuery 不允許無等號條件的 LEFT ANTISEMI JOIN），
-- 同時確保 seed 為空時仍會回傳全部 125 筆缺漏而失敗。
covered_combinations as (

    select distinct
        every_combination.r_score,
        every_combination.f_score,
        every_combination.m_score
    from every_combination
    inner join {{ ref('rfm_segment_rules') }} as rules
        on every_combination.r_score between rules.r_min and rules.r_max
        and every_combination.f_score between rules.f_min and rules.f_max
        and every_combination.m_score between rules.m_min and rules.m_max

)

select
    every_combination.r_score,
    every_combination.f_score,
    every_combination.m_score
from every_combination
left join covered_combinations
    on every_combination.r_score = covered_combinations.r_score
    and every_combination.f_score = covered_combinations.f_score
    and every_combination.m_score = covered_combinations.m_score
where covered_combinations.r_score is null
