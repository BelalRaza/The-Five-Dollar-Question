-- Groups of accounts joined by phones and cards, rebuilt for every day.
-- The snapshot for a day uses only links seen before that day began.

-- Connect each account to the first account seen on the same phone or card.
-- This gives the same groups as connecting every pair, with far fewer rows.
CREATE TABLE account_edges AS
WITH ordered AS (
    SELECT
        user_id,
        first_seen,
        first_value(user_id) OVER (
            PARTITION BY link_type, link_id ORDER BY first_seen, user_id
        ) AS first_user
    FROM links
)
SELECT first_user, user_id AS later_user, min(first_seen) AS active_from
FROM ordered
WHERE user_id <> first_user
GROUP BY first_user, later_user;

-- Every account starts as its own group, then keeps adopting the smallest
-- group number among its neighbours until nothing changes.
-- USING KEY keeps one current row per account instead of every step.
CREATE TABLE account_groups AS
WITH RECURSIVE
days AS (
    SELECT DISTINCT claim_day AS day FROM claims
),
neighbours AS (
    SELECT day, first_user AS a, later_user AS b
    FROM days JOIN account_edges ON active_from < day
    UNION ALL
    SELECT day, later_user, first_user
    FROM days JOIN account_edges ON active_from < day
),
grouped(day, user_id, group_id) USING KEY (day, user_id) AS (
    SELECT DISTINCT day, a, a FROM neighbours
    UNION
    SELECT n.day, n.b, min(g.group_id)
    FROM grouped g
    JOIN neighbours n ON n.day = g.day AND n.a = g.user_id
    JOIN recurring.grouped current ON current.day = n.day AND current.user_id = n.b
    WHERE g.group_id < current.group_id
    GROUP BY n.day, n.b
)
SELECT day, user_id, group_id FROM grouped;
