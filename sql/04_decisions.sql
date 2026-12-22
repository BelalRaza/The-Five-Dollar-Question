-- Turn signals into a score, a chance of abuse, and the cheapest action.

-- Points were set by hand from signal_quality, using audited claims only.
-- Shared IP addresses earn no points: too many genuine people share them.
CREATE TABLE claim_scores AS
WITH points AS (
    SELECT
        claim_id,
        CASE WHEN device_prior_claims >= 3 THEN 6
             WHEN device_prior_claims = 2 THEN 4
             WHEN device_prior_claims = 1 THEN 2 ELSE 0 END AS phone_points,
        CASE WHEN card_prior_claims >= 3 THEN 5
             WHEN card_prior_claims = 2 THEN 3
             WHEN card_prior_claims = 1 THEN 2 ELSE 0 END   AS card_points,
        CASE WHEN group_size >= 10 THEN 3
             WHEN group_size >= 4 THEN 1 ELSE 0 END         AS group_points,
        CASE WHEN device_signups_24h >= 2 THEN 1 ELSE 0 END AS burst_points,
        CASE WHEN linked_to_referrer THEN 1 ELSE 0 END      AS referrer_points,
        CASE WHEN older_never_paid_share > 0.5 THEN 1 ELSE 0 END AS never_paid_points,
        CASE WHEN minutes_to_first_use <= 11 THEN 1 ELSE 0 END   AS speed_points
    FROM claim_signals
),
scored AS (
    SELECT *, phone_points + card_points + group_points + burst_points
              + referrer_points + never_paid_points + speed_points AS score
    FROM points
)
SELECT
    *,
    -- Wide enough that every band has at least 50 audited claims.
    CASE WHEN score = 0 THEN 1 WHEN score = 1 THEN 2 WHEN score = 2 THEN 3
         WHEN score <= 4 THEN 4 WHEN score <= 6 THEN 5 ELSE 6 END AS band
FROM scored;

-- Chance of abuse in each band, from audits finished before week 9.
-- Adding 1 abusive and 1 genuine claim stops a small band claiming 0% or 100%.
CREATE TABLE band_probability AS
SELECT
    s.band,
    CASE s.band WHEN 1 THEN '0' WHEN 2 THEN '1' WHEN 3 THEN '2'
                WHEN 4 THEN '3-4' WHEN 5 THEN '5-6' ELSE '7+' END AS score_range,
    count(*)                                             AS audited_claims,
    count(*) FILTER (a.outcome = 'abusive')              AS abusive_claims,
    (count(*) FILTER (a.outcome = 'abusive') + 1) / (count(*) + 2) AS p_abuse
FROM claim_scores s
JOIN raw.audits a USING (claim_id)
WHERE a.audited_at < TIMESTAMP '2026-03-02'
GROUP BY s.band;

-- The base case, plus each uncertain assumption moved alone to its low and high.
CREATE TABLE scenarios AS
WITH choices AS (
    SELECT 'base' AS scenario, NULL AS changed, NULL AS side
    UNION ALL
    SELECT name || '_' || side, name, side
    FROM raw.assumptions CROSS JOIN (VALUES ('low'), ('high')) AS s(side)
    WHERE low <> high
),
filled AS (
    SELECT c.scenario, a.name,
           CASE WHEN a.name = c.changed AND c.side = 'low' THEN a.low
                WHEN a.name = c.changed AND c.side = 'high' THEN a.high
                ELSE a.base END AS value
    FROM choices c CROSS JOIN raw.assumptions a
)
SELECT
    scenario,
    max(value) FILTER (name = 'promo_value_usd')         AS promo_usd,
    max(value) FILTER (name = 'customer_value_usd')
      * max(value) FILTER (name = 'extra_churn_if_refused') AS refusal_usd,
    max(value) FILTER (name = 'review_cost_usd')         AS review_usd,
    1 - max(value) FILTER (name = 'reviewer_accuracy')   AS review_error,
    CAST(max(value) FILTER (name = 'reviews_per_week') AS INTEGER) AS reviews_per_week
FROM filled
GROUP BY scenario;

-- Claims that need a person are held until the end of the day. The day's review
-- slots then go to the claims where a review saves the most.
CREATE TABLE decisions AS
WITH costs AS (
    SELECT
        s.scenario, c.claim_id, c.claim_day, c.claimed_at, c.week, b.p_abuse,
        b.p_abuse * s.promo_usd         AS allow_cost,
        (1 - b.p_abuse) * s.refusal_usd AS withhold_cost,
        s.review_usd + s.review_error
          * (b.p_abuse * s.promo_usd + (1 - b.p_abuse) * s.refusal_usd) AS review_cost,
        -- Splits the weekly slots over seven days without losing any to rounding.
        isodow(c.claim_day) * s.reviews_per_week // 7
          - (isodow(c.claim_day) - 1) * s.reviews_per_week // 7 AS slots_today
    FROM claims c
    JOIN claim_scores USING (claim_id)
    JOIN band_probability b USING (band)
    CROSS JOIN scenarios s
),
queued AS (
    SELECT
        *,
        review_cost < least(allow_cost, withhold_cost) AS review_is_best,
        row_number() OVER (
            PARTITION BY scenario, claim_day
            ORDER BY least(allow_cost, withhold_cost) - review_cost DESC, claimed_at, claim_id
        ) AS queue_position
    FROM costs
)
SELECT
    scenario, claim_id, week, claim_day, p_abuse, review_is_best,
    CASE WHEN review_is_best AND queue_position <= slots_today THEN 'review'
         WHEN allow_cost <= withhold_cost THEN 'allow'
         ELSE 'withhold' END AS action
FROM queued;
