-- The final test: weeks 9 to 12, scored against the hidden answers.
-- Run by evaluate.py, which first checks that the rules are still locked.

-- What each policy did with every claim, in every what-if scenario.
CREATE TABLE outcomes AS
WITH policies AS (
    SELECT d.scenario, d.claim_id, v.policy, v.action
    FROM a.decisions d
    JOIN a.scenarios s USING (scenario)
    JOIN a.claim_signals g USING (claim_id)
    CROSS JOIN LATERAL (VALUES
        ('1. Allow everything', 'allow'),
        ('2. One claim per phone', CASE WHEN g.device_prior_claims > 0 THEN 'withhold' ELSE 'allow' END),
        ('3. Our score', d.action),
        -- Separates the value of the score from the value of the reviewers.
        ('4. Our score, no reviewers',
         CASE WHEN d.p_abuse * s.promo_usd <= (1 - d.p_abuse) * s.refusal_usd
              THEN 'allow' ELSE 'withhold' END)
    ) AS v(policy, action)
    WHERE d.week BETWEEN 9 AND 12
)
SELECT
    p.*, c.promo_id, c.claimed_at, t.is_abusive, u.group_name,
    coalesce(u.pattern, u.lookalike, 'ordinary') AS kind,
    -- Reviewers sometimes err, so a reviewed claim counts as partly refused.
    CASE p.action WHEN 'allow' THEN 0.0 WHEN 'withhold' THEN 1.0
         ELSE CASE WHEN t.is_abusive THEN 1 - s.review_error ELSE s.review_error END
    END AS chance_refused,
    s.promo_usd, s.refusal_usd,
    CASE WHEN p.action = 'review' THEN s.review_usd ELSE 0 END AS review_usd
FROM policies p
JOIN a.scenarios s USING (scenario)
JOIN a.claims c USING (claim_id)
JOIN truth.claim_truth t USING (claim_id)
JOIN truth.user_truth u ON u.user_id = c.subject_id;

CREATE TABLE policy_results AS
SELECT
    scenario,
    policy,
    count(*)                                                 AS claims,
    count(*) FILTER (action = 'withhold')                    AS withheld,
    count(*) FILTER (action = 'review')                      AS reviewed,
    sum(chance_refused * promo_usd) FILTER (is_abusive)      AS abuse_stopped_usd,
    sum(chance_refused * refusal_usd) FILTER (NOT is_abusive) AS genuine_refused_usd,
    sum(review_usd)                                          AS review_usd,
    sum(CASE WHEN is_abusive THEN chance_refused * promo_usd
             ELSE -chance_refused * refusal_usd END - review_usd) AS net_saving_usd,
    avg(chance_refused) FILTER (is_abusive)                  AS share_of_abuse_stopped,
    avg(is_abusive::INT) FILTER (action = 'withhold')        AS share_of_withheld_abusive,
    1000 * avg(chance_refused) FILTER (NOT is_abusive)       AS genuine_refused_per_1000,
    sum((1 - chance_refused) * promo_usd) FILTER (is_abusive)
      / sum((1 - chance_refused) * promo_usd)                AS abuse_loss_rate
FROM outcomes
GROUP BY scenario, policy;

-- Who gets refused: abuse caught by pattern, genuine customers hurt by type.
CREATE TABLE results_by_kind AS
SELECT policy, is_abusive, kind, count(*) AS claims, avg(chance_refused) AS share_refused
FROM outcomes
WHERE scenario = 'base'
GROUP BY policy, is_abusive, kind;

-- For rings that began after week 8: how many claims were paid before the
-- policy first withheld or reviewed one?
CREATE TABLE ring_detection AS
WITH ordered AS (
    SELECT policy, kind, group_name, action,
           row_number() OVER (PARTITION BY policy, group_name ORDER BY claimed_at, claim_id) AS n
    FROM outcomes
    WHERE scenario = 'base' AND kind IN ('B_farm', 'D_careful_ring') AND promo_id = 'NEWUSER'
      AND group_name NOT IN (
          SELECT u.group_name FROM truth.user_truth u
          JOIN a.claims c ON c.subject_id = u.user_id
          WHERE c.week <= 8 AND u.group_name IS NOT NULL)
),
rings AS (
    SELECT policy, kind, group_name, count(*) AS claims,
           min(n) FILTER (action <> 'allow') - 1 AS paid_before_caught
    FROM ordered GROUP BY policy, kind, group_name
)
SELECT policy, kind, count(*) AS rings, count(paid_before_caught) AS rings_caught,
       median(claims) AS median_ring_claims, median(paid_before_caught) AS median_paid_before_caught
FROM rings
GROUP BY policy, kind;

-- Did the chances learned in weeks 1 to 8 still hold in weeks 9 to 12?
CREATE TABLE probability_check AS
SELECT b.score_range, b.p_abuse AS expected, avg(t.is_abusive::INT) AS actual,
       avg(t.is_abusive::INT) FILTER (u.pattern IS DISTINCT FROM 'D_careful_ring') AS actual_without_d,
       count(*) AS claims
FROM a.claims c
JOIN a.claim_scores s USING (claim_id)
JOIN a.band_probability b USING (band)
JOIN truth.claim_truth t USING (claim_id)
JOIN truth.user_truth u ON u.user_id = c.subject_id
WHERE c.week BETWEEN 9 AND 12
GROUP BY b.band, b.score_range, b.p_abuse;
