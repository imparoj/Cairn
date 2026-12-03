-- model: analytics.dim_customer
-- Customer dimension with pseudonymized identifiers.
SELECT
  s.customer_id + 100000          AS customer_key,
  s.customer_id                   AS customer_id,
  sha256(s.email_normalized)      AS email_hash,
  s.country_code                  AS country_code,
  s.registered_at                 AS registered_at
FROM "staging.stg_customers" s
