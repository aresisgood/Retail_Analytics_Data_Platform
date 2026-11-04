# 0002 MVP 使用 PostgreSQL，第二階段以同一套 dbt 模型部署到 BigQuery

- 狀態：Accepted
- 日期：2026-10-22

## 背景

台灣 DE 職缺常要求雲端資料倉儲（BigQuery/GCP 尤其常見），但 MVP 需要能在本機以 Docker 一鍵重現，且不依賴雲端帳號。

## 決策

- MVP 的資料倉儲為 docker-compose 中的 PostgreSQL。
- dbt 模型避免使用 Postgres 專屬語法；無法避免時以 dbt macro（cross-database）包裝。
- 第二階段新增 BigQuery target（dbt-bigquery，可用 BigQuery Sandbox），同一套模型在兩個 target 都能 build。

## 後果

- 本機與 CI 只需要 Docker，無雲端成本。
- 撰寫模型時需注意跨資料庫相容性（日期函式、字串函式、hash）。
