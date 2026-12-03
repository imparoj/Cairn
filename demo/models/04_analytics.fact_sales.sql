-- model: analytics.fact_sales
-- Sales fact at order-line grain.
SELECT
  o.order_line_id      AS sales_line_id,
  d.customer_key       AS customer_key,
  o.order_id,
  o.order_date         AS order_date,
  o.channel,
  o.sku,
  o.quantity,
  o.gross_amount,
  o.net_amount         AS net_amount,
  d.country_code       AS region,
  CURRENT_TIMESTAMP    AS loaded_at
FROM "staging.stg_orders" o
LEFT JOIN "analytics.dim_customer" d ON d.customer_id = o.customer_id
