-- Tidy the raw tables. Nothing here judges whether a claim is abusive.

-- subject_id is the new account a claim depends on:
--   NEWUSER   the person claiming the discount
--   REFERRAL  the invited friend (is this friend a real, separate person?)
CREATE TABLE claims AS
SELECT
    claim_id,
    promo_id,
    user_id                                 AS claimant_id,
    coalesce(referred_id, user_id)          AS subject_id,
    claimed_at,
    CAST(claimed_at AS DATE)                AS claim_day,
    date_diff('day', DATE '2026-01-05', CAST(claimed_at AS DATE)) // 7 + 1 AS week
FROM raw.promo_claims;

-- When each account was first seen with each phone and card.
-- IP addresses are left out: one office would join hundreds of strangers.
CREATE TABLE links AS
SELECT user_id, 'device' AS link_type, device_id AS link_id, min(login_at) AS first_seen
FROM raw.logins
GROUP BY user_id, device_id
UNION ALL
SELECT user_id, 'card', card_id, min(added_at)
FROM raw.user_cards
GROUP BY user_id, card_id;
