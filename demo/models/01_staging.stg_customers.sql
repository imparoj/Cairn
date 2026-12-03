-- model: staging.stg_customers
-- Cleansed, de-duplicated customer records (one row per customer_id).
SELECT
  c.customer_id               AS customer_id,
  LOWER(TRIM(c.email))        AS email_normalized,
  c.full_name                 AS full_name,
  c.date_of_birth             AS date_of_birth,
  UPPER(c.country_code)       AS country_code,
  c.created_at                AS registered_at
FROM "crm.customers" c
WHERE c.email IS NOT NULL
GROUP BY c.customer_id
