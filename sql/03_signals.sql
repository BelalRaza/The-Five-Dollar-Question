-- One row per claim, using only what was known at claimed_at.

-- Accounts that share a phone or card with the subject right now.
-- This also catches links made earlier the same day.
CREATE TABLE direct_links AS
SELECT DISTINCT c.claim_id, theirs.user_id AS other_id, theirs.link_type
FROM claims c
JOIN links mine
  ON mine.user_id = c.subject_id AND mine.first_seen <= c.claimed_at
JOIN links theirs
  ON theirs.link_type = mine.link_type AND theirs.link_id = mine.link_id
 AND theirs.user_id <> c.subject_id AND theirs.first_seen <= c.claimed_at;

-- Direct links plus everyone in the groups they belonged to this morning.
CREATE TABLE group_members AS
WITH entry_points AS (
    SELECT claim_id, subject_id AS user_id FROM claims
    UNION
    SELECT claim_id, other_id FROM direct_links
)
SELECT claim_id, other_id AS member_id FROM direct_links
UNION
SELECT e.claim_id, member.user_id
FROM entry_points e
JOIN claims c USING (claim_id)
JOIN account_groups mine ON mine.day = c.claim_day AND mine.user_id = e.user_id
JOIN account_groups member ON member.day = mine.day AND member.group_id = mine.group_id
WHERE member.user_id <> c.subject_id;

CREATE TABLE claim_signals AS
WITH prior_claims AS (
    -- Linked accounts that already used the same promotion.
    SELECT
        d.claim_id,
        count(DISTINCT d.other_id) FILTER (d.link_type = 'device') AS device_prior_claims,
        count(DISTINCT d.other_id) FILTER (d.link_type = 'card')   AS card_prior_claims
    FROM direct_links d
    JOIN claims c USING (claim_id)
    JOIN claims earlier
      ON earlier.subject_id = d.other_id
     AND earlier.promo_id = c.promo_id
     AND earlier.claimed_at < c.claimed_at
    GROUP BY d.claim_id
),
signup_burst AS (
    -- Other sign-ups on the same phone within 24 hours of the subject's.
    SELECT d.claim_id, count(*) AS other_signups
    FROM direct_links d
    JOIN claims c USING (claim_id)
    JOIN raw.users subject ON subject.user_id = c.subject_id
    JOIN raw.users other ON other.user_id = d.other_id
    WHERE d.link_type = 'device'
      AND other.signup_at BETWEEN subject.signup_at - INTERVAL 24 HOUR
                              AND subject.signup_at + INTERVAL 24 HOUR
      AND other.signup_at <= c.claimed_at
    GROUP BY d.claim_id
),
first_full_price AS (
    SELECT user_id, min(requested_at) AS paid_at
    FROM raw.rides
    WHERE discount_usd = 0
    GROUP BY user_id
),
group_history AS (
    -- "Older" members joined 14+ days ago, so they have had time to come back.
    SELECT
        m.claim_id,
        count(*) AS members,
        count(*) FILTER (u.signup_at <= c.claimed_at - INTERVAL 14 DAY) AS older_members,
        count(*) FILTER (
            u.signup_at <= c.claimed_at - INTERVAL 14 DAY
            AND (p.paid_at IS NULL OR p.paid_at >= c.claimed_at)
        ) AS older_never_paid
    FROM group_members m
    JOIN claims c USING (claim_id)
    JOIN raw.users u ON u.user_id = m.member_id
    LEFT JOIN first_full_price p ON p.user_id = m.member_id
    GROUP BY m.claim_id
),
referrer_link AS (
    SELECT DISTINCT d.claim_id
    FROM direct_links d
    JOIN claims c USING (claim_id)
    JOIN raw.referrals r ON r.referred_id = c.subject_id AND r.referrer_id = d.other_id
),
first_ride AS (
    SELECT user_id, min(requested_at) AS rode_at FROM raw.rides GROUP BY user_id
),
shared_ip AS (
    -- Supporting evidence only: offices and phone networks share addresses.
    SELECT c.claim_id, count(DISTINCT theirs.user_id) AS accounts
    FROM claims c
    JOIN raw.logins mine
      ON mine.user_id = c.subject_id
     AND mine.login_at BETWEEN c.claimed_at - INTERVAL 24 HOUR AND c.claimed_at
    JOIN raw.logins theirs
      ON theirs.ip_address = mine.ip_address AND theirs.user_id <> mine.user_id
     AND theirs.login_at BETWEEN c.claimed_at - INTERVAL 24 HOUR AND c.claimed_at
    GROUP BY c.claim_id
)
SELECT
    c.claim_id,
    c.promo_id,
    c.week,
    c.claimed_at,
    coalesce(pc.device_prior_claims, 0)   AS device_prior_claims,
    coalesce(pc.card_prior_claims, 0)     AS card_prior_claims,
    coalesce(gh.members, 0) + 1           AS group_size,
    coalesce(sb.other_signups, 0) + 1     AS device_signups_24h,
    rl.claim_id IS NOT NULL               AS linked_to_referrer,
    coalesce(gh.older_members, 0)         AS older_members,
    gh.older_never_paid / nullif(gh.older_members, 0) AS older_never_paid_share,
    -- A new-user claim is made while booking the first ride. A referral claim
    -- comes after it, so use the friend's ride, which is already in the past.
    date_diff('second', u.signup_at,
              CASE c.promo_id WHEN 'NEWUSER' THEN c.claimed_at ELSE fr.rode_at END
    ) / 60.0                              AS minutes_to_first_use,
    coalesce(ip.accounts, 0)              AS ip_accounts_24h
FROM claims c
JOIN raw.users u ON u.user_id = c.subject_id
LEFT JOIN prior_claims pc USING (claim_id)
LEFT JOIN signup_burst sb USING (claim_id)
LEFT JOIN group_history gh USING (claim_id)
LEFT JOIN referrer_link rl ON rl.claim_id = c.claim_id
LEFT JOIN first_ride fr ON fr.user_id = c.subject_id
LEFT JOIN shared_ip ip ON ip.claim_id = c.claim_id;
