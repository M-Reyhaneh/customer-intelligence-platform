WITH delivered_orders AS (
    SELECT
        dc.customer_unique_id,
        fo.order_id,
        fo.order_purchase_timestamp,
        ROW_NUMBER() OVER (
            PARTITION BY dc.customer_unique_id
            ORDER BY fo.order_purchase_timestamp, fo.order_id
        ) AS purchase_number
    FROM analytics.fact_orders AS fo
    JOIN analytics.dim_customers AS dc
        ON fo.customer_id = dc.customer_id
    WHERE fo.order_status = 'delivered'
),

customer_purchases AS (
    SELECT
        customer_unique_id,
        MIN(order_purchase_timestamp)
            FILTER (WHERE purchase_number = 1) AS first_purchase_at,
        MIN(order_purchase_timestamp)
            FILTER (WHERE purchase_number = 2) AS second_purchase_at
    FROM delivered_orders
    GROUP BY customer_unique_id
),

dataset_end AS (
    SELECT
        MAX(order_purchase_timestamp) AS max_purchase_at
    FROM delivered_orders
),

eligible_customers AS (
    SELECT
        cp.customer_unique_id,
        cp.first_purchase_at,
        cp.second_purchase_at,
        CASE
            WHEN cp.second_purchase_at IS NOT NULL
             AND cp.second_purchase_at <= cp.first_purchase_at + INTERVAL '90 days'
            THEN 1
            ELSE 0
        END AS repeated_within_90_days
    FROM customer_purchases cp
    CROSS JOIN dataset_end de
    WHERE cp.first_purchase_at <= de.max_purchase_at - INTERVAL '90 days'
)

SELECT
    COUNT(*) AS eligible_customers,
    SUM(repeated_within_90_days) AS repeat_customers_90d,

    ROUND(
        AVG(repeated_within_90_days::numeric) * 100,
        2
    ) AS repeat_rate_90d_pct

FROM eligible_customers;