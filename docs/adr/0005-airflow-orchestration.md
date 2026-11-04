# 0005 以 Airflow 作為排程與編排工具

- 狀態：Accepted
- 日期：2026-10-22

## 背景

作者先前的 MOI 規劃選用 Prefect。本專案目標為台灣 DE 職缺，Airflow 在職缺中出現頻率明顯較高。

## 決策

- docker-compose 中加入 Airflow（LocalExecutor，metadata DB 與資料倉儲分開）。
- 一個每日 DAG：偵測新批次檔 → 載入 raw → dbt build → 產出 Run Summary。
- 設定 retry 與失敗通知（MVP 先寫入 log／Run Summary，不串外部通訊服務）。
- 支援 catchup，以逐日重播歷史資料作為 Demo。

## 後果

- 本機資源需求增加（開發機 32GB RAM，可接受）。
- Airflow 是 MVP 中第一個可延後的項目；Pipeline 必須能在沒有 Airflow 時以單一指令執行。
