-- model: marts.revenue_monthly
-- Monthly revenue by region and channel.
SELECT
  SUBSTR(f.order_date, 1, 7)       AS month,
  f.region                         AS region,
  f.channel                        AS channel,
  ROUND(SUM(f.net_amount), 2)      AS net_revenue,
  COUNT(DISTINCT f.order_id)       AS orders,
  MAX(f.loaded_at)                 AS loaded_at
FROM "analytics.fact_sales" f
GROUP BY 1, 2, 3
