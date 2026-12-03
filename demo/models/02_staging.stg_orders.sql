-- model: staging.stg_orders
-- Orders joined with their line items, one row per line.
SELECT
  i.order_item_id                                                   AS order_line_id,
  o.order_id                                                        AS order_id,
  o.customer_id                                                     AS customer_id,
  o.order_date                                                      AS order_date,
  o.channel                                                         AS channel,
  i.sku                                                             AS sku,
  i.quantity                                                        AS quantity,
  ROUND(i.quantity * i.unit_price, 2)                               AS gross_amount,
  ROUND(i.quantity * i.unit_price - i.discount_amount - i.returned_amount, 2) AS net_amount,
  o.currency                                                        AS currency
FROM "crm.order_items" i
JOIN "crm.orders" o ON o.order_id = i.order_id
