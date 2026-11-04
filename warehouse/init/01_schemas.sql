-- Loader 負責的兩個 schema。staging / intermediate / marts 由 dbt 自行建立。
-- 資料表（raw 原始列、audit.etl_load_log）的 DDL 屬於 Loader 設計，之後由 Loader 建立。
CREATE SCHEMA IF NOT EXISTS raw;
CREATE SCHEMA IF NOT EXISTS audit;
