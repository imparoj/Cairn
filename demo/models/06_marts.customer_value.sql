-- model: marts.customer_value
-- Lifetime value per customer. Uses a CTE, so lineage has to be traced through it.
WITH orders_per_customer AS (
  SELECT
    f.customer_key               AS customer_key,
    COUNT(DISTINCT f.order_id)   AS order_count,
    SUM(f.net_amount)            AS lifetime_net,
    MIN(f.order_date)            AS first_order_date,
    MAX(f.order_date)            AS last_order_date
  FROM "analytics.fact_sales" f
  WHERE f.customer_key IS NOT NULL
  GROUP BY f.customer_key
)
SELECT
  d.customer_key                 AS customer_key,
  d.country_code                 AS country_code,
  o.order_count                  AS order_count,
  ROUND(o.lifetime_net, 2)       AS lifetime_value,
  o.first_order_date             AS first_order_date,
  o.last_order_date              AS last_order_date,
  CURRENT_TIMESTAMP              AS loaded_at
FROM "analytics.dim_customer" d
JOIN orders_per_customer o ON o.customer_key = d.customer_key
