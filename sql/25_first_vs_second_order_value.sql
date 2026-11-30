WITH delivered_orders AS (
    SELECT
        dc.customer_unique_id,
        fo.order_id,
        fo.order_purchase_timestamp,
        fo.item_value,
        ROW_NUMBER() OVER (
            PARTITION BY dc.customer_unique_id
            ORDER BY fo.order_purchase_timestamp, fo.order_id
        ) AS purchase_number
    FROM analytics.fact_orders AS fo
    JOIN analytics.dim_customers AS dc
        ON fo.customer_id = dc.customer_id
    WHERE fo.order_status = 'delivered'
),

paired_orders AS (
    SELECT
        customer_unique_id,
        MAX(CASE WHEN purchase_number = 1 THEN item_value END) AS first_order_value,
        MAX(CASE WHEN purchase_number = 2 THEN item_value END) AS second_order_value
    FROM delivered_orders
    WHERE purchase_number <= 2
    GROUP BY customer_unique_id
)

SELECT
    COUNT(*) AS paired_customers,

    ROUND(AVG(first_order_value), 2) AS avg_first_order_value,
    ROUND(AVG(second_order_value), 2) AS avg_second_order_value,

    ROUND(AVG(second_order_value - first_order_value), 2)
        AS avg_value_difference,

    ROUND(
        PERCENTILE_CONT(0.5)
        WITHIN GROUP (
            ORDER BY second_order_value - first_order_value
        )::numeric,
        2
    ) AS median_value_difference,

    ROUND(
        STDDEV_SAMP(second_order_value - first_order_value),
        2
    ) AS stddev_value_difference,

    ROUND(MIN(second_order_value - first_order_value), 2)
        AS min_difference,

    ROUND(MAX(second_order_value - first_order_value), 2)
        AS max_difference

FROM paired_orders
WHERE first_order_value IS NOT NULL
  AND second_order_value IS NOT NULL;