-- How often is each signal right? Uses only audits finished before week 9.
CREATE TABLE signal_quality AS
WITH audited AS (
    SELECT s.*, (a.outcome = 'abusive')::INT AS abusive
    FROM claim_signals s
    JOIN raw.audits a USING (claim_id)
    WHERE a.audited_at < TIMESTAMP '2026-03-02'
),
bands AS (
    SELECT 'All audited claims' AS signal, 'all' AS band, abusive FROM audited
    UNION ALL
    SELECT 'Phone: linked accounts that already claimed',
           CASE WHEN device_prior_claims >= 3 THEN '3+' ELSE device_prior_claims::VARCHAR END, abusive FROM audited
    UNION ALL
    SELECT 'Card: linked accounts that already claimed',
           CASE WHEN card_prior_claims >= 3 THEN '3+' ELSE card_prior_claims::VARCHAR END, abusive FROM audited
    UNION ALL
    SELECT 'Group size',
           CASE WHEN group_size = 1 THEN '1' WHEN group_size <= 3 THEN '2-3'
                WHEN group_size <= 9 THEN '4-9' ELSE '10+' END, abusive FROM audited
    UNION ALL
    SELECT 'Sign-ups on phone within 24h',
           CASE WHEN device_signups_24h >= 3 THEN '3+' ELSE device_signups_24h::VARCHAR END, abusive FROM audited
    UNION ALL
    SELECT 'Shares phone or card with referrer', linked_to_referrer::VARCHAR, abusive FROM audited
    UNION ALL
    SELECT 'Older linked accounts that never paid full price',
           CASE WHEN older_members = 0 THEN 'no older accounts'
                WHEN older_never_paid_share > 0.5 THEN 'most' ELSE 'half or fewer' END, abusive FROM audited
    UNION ALL
    SELECT 'Used promo within 11 min of sign-up', (minutes_to_first_use <= 11)::VARCHAR, abusive FROM audited
    UNION ALL
    SELECT 'Other accounts on same IP in 24h',
           CASE WHEN ip_accounts_24h = 0 THEN '0' WHEN ip_accounts_24h <= 4 THEN '1-4' ELSE '5+' END, abusive FROM audited
)
SELECT signal, band, count(*) AS audited_claims, sum(abusive) AS abusive_claims,
       round(100 * avg(abusive), 1) AS abuse_pct
FROM bands
GROUP BY signal, band;
