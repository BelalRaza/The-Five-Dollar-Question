-- A first look at cost, on audited claims from weeks 1 to 8 only.
-- Optimistic: these are the claims the points and probabilities were set on.
CREATE TABLE training_check AS
WITH audited AS (
    SELECT a.claim_id, a.outcome = 'abusive' AS abusive, d.action, g.device_prior_claims
    FROM raw.audits a
    JOIN decisions d ON d.claim_id = a.claim_id AND d.scenario = 'base'
    JOIN claim_signals g ON g.claim_id = a.claim_id
    WHERE a.audited_at < TIMESTAMP '2026-03-02'
),
policies AS (
    SELECT '1. Allow everything' AS policy, abusive, 'allow' AS action FROM audited
    UNION ALL
    SELECT '2. One claim per phone', abusive,
           CASE WHEN device_prior_claims > 0 THEN 'withhold' ELSE 'allow' END FROM audited
    UNION ALL
    SELECT '3. Our score', abusive, action FROM audited
)
SELECT
    policy,
    count(*)                                               AS claims,
    count(*) FILTER (action = 'review')                    AS reviewed,
    count(*) FILTER (action = 'withhold')                  AS withheld,
    count(*) FILTER (action = 'withhold' AND abusive)      AS withheld_abusive,
    count(*) FILTER (action = 'withhold' AND NOT abusive)  AS withheld_genuine,
    1000 * avg(CASE
        WHEN action = 'allow'    THEN CASE WHEN abusive THEN promo_usd ELSE 0 END
        WHEN action = 'withhold' THEN CASE WHEN abusive THEN 0 ELSE refusal_usd END
        ELSE review_usd + review_error * CASE WHEN abusive THEN promo_usd ELSE refusal_usd END
    END)                                                   AS cost_per_1000_claims
FROM policies CROSS JOIN (SELECT * FROM scenarios WHERE scenario = 'base')
GROUP BY policy;
