-- Sparse recorded order-item counts at category × Monday-start week.
-- Parameters: inclusive purchase start date, exclusive purchase end date.
-- All order statuses are included; no future outcomes are used.
-- Run with psycopg bound parameters, not string interpolation.

SELECT
    DATE_TRUNC('week', f.order_purchase_date)::date AS week_start,
    p.product_category_name_display AS category,
    COUNT(*) AS item_count
FROM analytics.fact_order_items f
JOIN analytics.dim_products p
    ON f.product_id = p.product_id
WHERE f.order_purchase_date >= %s
  AND f.order_purchase_date < %s
GROUP BY 1, 2
ORDER BY 1, 2;
