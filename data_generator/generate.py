"""Create the simulated ride-hailing world described in DESIGN.md.

Writes two databases:
  data/promo.duckdb  what an analyst at the company could see
  data/truth.duckdb  the hidden answers, used only for final scoring

Abuse pattern D was added after the rules were locked. It has its own random
numbers, so weeks 1 to 8 are identical with and without it.

Run: .venv/bin/python data_generator/generate.py
     add --without-d --out FOLDER to build the world as it was before the lock
"""
import argparse
import csv
import math
import random
import tempfile
from bisect import bisect_left
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path

import duckdb

SEED = 42
START = datetime(2026, 1, 5)  # a Monday; the service launches in a new market
DAYS = 84
AUDIT_DAYS = 56  # audits sample claims from weeks 1 to 8 only
AUDIT_RATE = 0.10

N_GENUINE = 40_000
N_HOUSEHOLDS = 2_000
N_SECOND_HAND = 800
N_POPULAR = 150
N_TOURISTS = 3_000
N_SOLO = 400
N_FARMS = 28
N_SELF_REFERRERS = 60
N_CAREFUL_RINGS = 8
CAREFUL_START = 56  # pattern D appears only in weeks 9 to 12

PROMO_VALUE = 5.0
CITIES = ["Singapore", "Kuala Lumpur", "Jakarta", "Manila"]
DATA = Path(__file__).resolve().parent.parent / "data"

# All times are in days since START.
MINUTE = 1 / 1440
HOUR = 1 / 24

main_rng = random.Random(SEED)
careful_rng = random.Random(SEED + 1)
rng = main_rng  # switched to careful_rng only while creating pattern D


@dataclass(eq=False)
class Account:
    signup: float
    city: str
    device: str
    ips: list
    card: str | None = None
    lookalike: str | None = None      # why a genuine person may look suspicious
    pattern: str | None = None        # abuse pattern, for fake accounts only
    group: str | None = None
    referrer: "Account | None" = None
    second_device: tuple | None = None  # (from_day, device)
    claims_new_user: bool = True
    quick_claim: float = 0.3          # chance of claiming within minutes
    max_rides: int = 60
    gap: float = 9.0                  # average days between rides
    stop: float = DAYS
    drivers: list | None = None       # pattern D always rides with the same few
    area: str | None = None
    user_id: int = 0
    rides: list = field(default_factory=list)


def token(prefix):
    return f"{prefix}_{rng.getrandbits(48):012x}"


def new_ip():
    return ".".join(str(rng.randint(1, 254)) for _ in range(4))


MOBILE_IPS = {c: [new_ip() for _ in range(150)] for c in CITIES}  # shared by carriers
WIFI_IPS = {c: [new_ip() for _ in range(15)] for c in CITIES}     # offices, universities
HOUR_WEIGHTS = [1, 1, 1, 1, 1, 2, 4, 8, 9, 7, 6, 7, 8, 7, 6, 6, 7, 9, 10, 9, 7, 5, 3, 2]


def daytime(day):
    """A moment on the given day, following normal waking hours."""
    hour = rng.choices(range(24), HOUR_WEIGHTS)[0]
    return int(day) + (hour + rng.random()) * HOUR


def genuine(signup=None, city=None, **kw):
    city = city or rng.choice(CITIES)
    signup = daytime(rng.randrange(DAYS)) if signup is None else signup
    ips = [new_ip()]
    if rng.random() < 0.25:
        ips.append(rng.choice(WIFI_IPS[city]))
    a = Account(signup, city, token("dev"), ips, **kw)
    if a.card is None and rng.random() < 0.65:
        a.card = token("card")
    a.claims_new_user = rng.random() < 0.72
    a.gap = rng.lognormvariate(2.0, 0.7)
    if rng.random() < 0.30:           # many real customers try the app once
        a.max_rides = 1
    if rng.random() < 0.10:           # some buy a new phone
        a.second_device = (signup + rng.uniform(5, 60), token("dev"))
    return a


# ---------- genuine customers ----------

def households():
    out = []
    for i in range(N_HOUSEHOLDS):
        size = rng.choices([2, 3, 4, 5], [50, 28, 16, 6])[0]
        first = genuine(lookalike="family", group=f"family_{i}")
        shares_device = rng.random() < 0.5
        together = rng.random() < 0.2  # whole family signs up in one evening
        members = [first]
        for _ in range(size - 1):
            wait = rng.uniform(5, 180) * MINUTE if together else rng.expovariate(1 / 18)
            if first.signup + wait >= DAYS:
                continue
            m = genuine(first.signup + wait, first.city, lookalike="family", group=first.group)
            m.ips = first.ips
            if rng.random() < 0.4:  # relatives often invite each other
                m.referrer = first
            if shares_device:
                m.device, m.second_device = first.device, None
            if first.card and (not shares_device or rng.random() < 0.5):
                m.card = first.card
            members.append(m)
        out += members
    return out


def second_hand():
    out = []
    for i in range(N_SECOND_HAND):
        sold = rng.uniform(15, 75)
        old = genuine(daytime(rng.uniform(0, sold - 8)), group=f"phone_{i}", lookalike="second_hand")
        old.stop, old.second_device = sold, None
        new = genuine(daytime(sold + rng.uniform(1, 8)), old.city,
                      group=old.group, lookalike="second_hand")
        new.device = old.device
        out += [old, new]
    return out


def popular_referrers():
    out = []
    for i in range(N_POPULAR):
        star = genuine(daytime(rng.uniform(0, 45)), group=f"popular_{i}", lookalike="popular_referrer")
        campus = rng.choice(WIFI_IPS[star.city])
        star.ips.append(campus)
        out.append(star)
        for _ in range(rng.randint(8, 25)):
            t = star.signup + rng.expovariate(1 / 12)
            if t < DAYS:
                f = genuine(t, star.city, group=star.group, lookalike="popular_referrer", referrer=star)
                f.ips.append(campus)
                out.append(f)
    return out


def tourists():
    out = []
    for _ in range(N_TOURISTS):
        a = genuine(lookalike="tourist")
        a.max_rides, a.quick_claim, a.second_device = 1, 0.6, None
        out.append(a)
    return out


# ---------- abusers ----------

def fake(signup, city, device, ips, card, pattern, group, referrer=None):
    a = Account(signup, city, device, ips, card, None, pattern, group, referrer)
    a.quick_claim = 0.65
    a.max_rides = 1 if rng.random() < 0.85 else rng.randint(2, 4)  # a few pose as customers
    return a


def solo_repeaters():
    """Pattern A. The person's first account is genuine; the extra ones are not."""
    out = []
    for i in range(N_SOLO):
        main = genuine(daytime(rng.uniform(0, 70)), group=f"solo_{i}")
        main.second_device, main.claims_new_user = None, True
        out.append(main)
        for _ in range(rng.choices([1, 2, 3, 4], [35, 30, 20, 15])[0]):
            t = main.signup + rng.uniform(0.02, 1) + rng.expovariate(1 / 8)
            if t >= DAYS:
                continue
            same_device = rng.random() < 0.72
            same_card = main.card and rng.random() < (0.35 if same_device else 0.60)
            card = main.card if same_card else (token("card") if rng.random() < 0.2 else None)
            out.append(fake(t, main.city, main.device if same_device else token("dev"),
                            main.ips, card, "A_solo", main.group))
    return out


def device_farms():
    """Pattern B."""
    out = []
    for i in range(N_FARMS):
        size = int(math.exp(rng.uniform(math.log(20), math.log(200))))
        city = rng.choice(CITIES)
        devices = [token("dev") for _ in range(max(2, size // rng.randint(5, 20)))]
        cards = [token("card") for _ in range(max(1, size // rng.randint(5, 15)))]
        ips = [new_ip() for _ in range(rng.randint(2, 5))]
        begin, made = rng.uniform(0, 74), 0
        t = daytime(begin)
        while made < size:
            for _ in range(min(size - made, rng.randint(4, 25))):
                made += 1
                t += rng.expovariate(1 / 12) * MINUTE
                if t >= DAYS:
                    continue
                # A factory reset makes an old phone look new.
                device = token("dev") if rng.random() < 0.25 else rng.choice(devices)
                card = rng.choice(cards) if rng.random() < 0.6 else None
                out.append(fake(t, city, device, ips, card, "B_farm", f"farm_{i}"))
            t = daytime(t + rng.uniform(1, 6))
    return out


def self_referrers():
    """Pattern C. The referrer is a real person; the friends they refer are not."""
    out = []
    for i in range(N_SELF_REFERRERS):
        main = genuine(daytime(rng.uniform(0, 65)), group=f"selfref_{i}")
        main.second_device, main.claims_new_user = None, True
        spare = token("dev")
        out.append(main)
        for _ in range(rng.randint(3, 12)):
            t = main.signup + rng.uniform(0.05, 1) + rng.expovariate(1 / 9)
            if t < DAYS:
                device = main.device if rng.random() < 0.6 else spare
                card = main.card if rng.random() < 0.3 else None
                out.append(fake(t, main.city, device, main.ips, card,
                                "C_self_referral", main.group, main))
    return out


def careful_rings():
    """Pattern D. Drivers and riders cooperate. Every account has its own phone and
    pays cash, so nothing links them except the drivers and the pickup area."""
    out = []
    for i in range(N_CAREFUL_RINGS):
        city = rng.choice(CITIES)
        code = city[:3].upper()
        drivers = [f"{code}-D{n:03d}" for n in rng.sample(range(1, 301), 3)]
        area = f"{code}-{rng.randint(1, 20):02d}"
        begin = rng.uniform(CAREFUL_START, DAYS - 12)
        for _ in range(rng.randint(30, 80)):
            t = daytime(begin + rng.uniform(0, 12))
            if t < DAYS - HOUR:
                a = fake(t, city, token("dev"), [new_ip()], None, "D_careful_ring", f"careful_{i}")
                a.drivers, a.area = drivers, area
                out.append(a)
    return out


def add_ordinary_referrals(accounts):
    """About 15% of ordinary customers were invited by a random earlier customer."""
    pool = sorted((a for a in accounts if a.pattern is None), key=lambda a: a.signup)
    times = [a.signup for a in pool]
    for a in pool:
        if a.referrer is None and rng.random() < 0.15:
            earlier = bisect_left(times, a.signup)
            if earlier:
                a.referrer = pool[rng.randrange(earlier)]


# ---------- activity ----------

def plan_rides(a):
    if rng.random() < a.quick_claim:
        first = a.signup + rng.uniform(1, 10) * MINUTE
    else:
        first = a.signup + rng.expovariate(1 / 2.5) + 10 * MINUTE
    if a.pattern is None and not a.claims_new_user and rng.random() < 0.5:
        return  # signed up but never rode
    t = first
    while t < a.stop - HOUR and len(a.rides) < a.max_rides:
        a.rides.append(t)
        t = max(t + HOUR, daytime(t + rng.expovariate(1 / a.gap)))


def device_at(a, t):
    if a.second_device and t >= a.second_device[0]:
        return a.second_device[1]
    return a.device


def pick_ip(a):
    if rng.random() < 0.38:
        return rng.choice(MOBILE_IPS[a.city])
    return rng.choice(a.ips)


def stamp(t):
    return (START + timedelta(seconds=int(t * 86400))).isoformat(sep=" ")


def build_accounts(with_d):
    global rng
    accounts = households() + second_hand() + popular_referrers() + tourists()
    abusers = solo_repeaters() + device_farms() + self_referrers()
    accounts += abusers
    n = sum(a.pattern is None for a in accounts)
    accounts += [genuine() for _ in range(N_GENUINE - n)]
    # daytime() can push a late event past the end of the window
    kept = {id(a) for a in accounts if a.signup < DAYS - HOUR}
    accounts = [a for a in accounts if id(a) in kept]
    for a in accounts:
        if a.referrer and id(a.referrer) not in kept:
            a.referrer = None
    add_ordinary_referrals(accounts)
    if with_d:
        rng = careful_rng
        accounts += careful_rings()
        rng = main_rng
    accounts.sort(key=lambda a: a.signup)  # IDs must not reveal who is an abuser
    for i, a in enumerate(accounts, 1):
        a.user_id = i
    return accounts


def build_tables(accounts):
    global rng
    t = {k: [] for k in ("users", "logins", "user_cards", "referrals", "user_truth")}
    rides, claims = [], []
    for a in accounts:
        rng = careful_rng if a.pattern == "D_careful_ring" else main_rng
        plan_rides(a)
        t["users"].append((a.user_id, stamp(a.signup), a.city))
        t["user_truth"].append((a.user_id, a.pattern is not None, a.pattern, a.lookalike, a.group))
        t["logins"].append((a.user_id, a.device, pick_ip(a), stamp(a.signup)))
        if a.card and a.rides:
            t["user_cards"].append((a.user_id, a.card, stamp(max(a.signup, a.rides[0] - 2 * MINUTE))))
        if a.referrer:
            t["referrals"].append((a.referrer.user_id, a.user_id, stamp(a.signup)))
        for n, when in enumerate(a.rides):
            opened = max(a.signup, when - 3 * MINUTE)
            t["logins"].append((a.user_id, device_at(a, opened), pick_ip(a), stamp(opened)))
            promo = n == 0 and a.claims_new_user
            fare = round(min(60, 5 + rng.lognormvariate(1.5, 0.7)), 2)
            if a.pattern and promo:
                fare = round(rng.uniform(5, 9), 2)  # abusers pick short, nearly free rides
            pay = "card" if a.card and rng.random() < 0.85 else "cash"
            driver = f"{a.city[:3].upper()}-D{rng.randint(1, 300):03d}"
            area = f"{a.city[:3].upper()}-{rng.randint(1, 20):02d}"
            if a.drivers:
                driver, area = rng.choice(a.drivers), a.area
            rides.append((when, a.user_id, driver, area, stamp(when), fare,
                          PROMO_VALUE if promo else 0.0, pay))
            if promo:
                claimed = max(a.signup, when - 1 * MINUTE)
                claims.append((claimed, a.user_id, "NEWUSER", None, a.pattern is not None))
            if n == 0 and a.referrer:
                # Paid to the referrer once the friend finishes a first ride.
                claims.append((when + 30 * MINUTE, a.referrer.user_id, "REFERRAL",
                               a.user_id, a.pattern is not None))
    rng = main_rng
    rides.sort(key=lambda r: r[0])
    claims.sort(key=lambda c: c[0])
    t["logins"].sort(key=lambda r: (r[3], r[0]))
    t["rides"] = [(i, *r[1:]) for i, r in enumerate(rides, 1)]
    t["promo_claims"] = [(i, u, p, ref, stamp(w)) for i, (w, u, p, ref, _) in enumerate(claims, 1)]
    t["claim_truth"] = [(i, c[4]) for i, c in enumerate(claims, 1)]
    t["audits"] = [(i, stamp(w + rng.uniform(1, 5)), "abusive" if bad else "genuine")
                   for i, (w, _, _, _, bad) in enumerate(claims, 1)
                   if w < AUDIT_DAYS and rng.random() < AUDIT_RATE]
    t["promos"] = [("NEWUSER", "First ride discount", PROMO_VALUE),
                   ("REFERRAL", "Reward for inviting a friend", PROMO_VALUE)]
    t["assumptions"] = [
        ("promo_value_usd", 5, 5, 5), ("customer_value_usd", 30, 15, 60),
        ("extra_churn_if_refused", 0.20, 0.20, 0.20), ("review_cost_usd", 1, 0.5, 2),
        ("reviewer_accuracy", 0.90, 0.80, 0.95), ("reviews_per_week", 100, 50, 200)]
    return t


SCHEMA = {
    "users": "user_id INTEGER PRIMARY KEY, signup_at TIMESTAMP NOT NULL, city VARCHAR NOT NULL",
    "logins": "user_id INTEGER NOT NULL, device_id VARCHAR NOT NULL, ip_address VARCHAR NOT NULL, login_at TIMESTAMP NOT NULL",
    "user_cards": "user_id INTEGER NOT NULL, card_id VARCHAR NOT NULL, added_at TIMESTAMP NOT NULL",
    "promos": "promo_id VARCHAR PRIMARY KEY, description VARCHAR, value_usd DECIMAL(8,2)",
    "promo_claims": "claim_id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL, promo_id VARCHAR NOT NULL, referred_id INTEGER, claimed_at TIMESTAMP NOT NULL",
    "referrals": "referrer_id INTEGER NOT NULL, referred_id INTEGER PRIMARY KEY, referred_at TIMESTAMP NOT NULL",
    "rides": "ride_id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL, driver_id VARCHAR NOT NULL, pickup_area VARCHAR NOT NULL, requested_at TIMESTAMP NOT NULL, fare_usd DECIMAL(8,2) NOT NULL, discount_usd DECIMAL(8,2) NOT NULL, payment_type VARCHAR NOT NULL",
    "audits": "claim_id INTEGER PRIMARY KEY, audited_at TIMESTAMP NOT NULL, outcome VARCHAR NOT NULL",
    "assumptions": "name VARCHAR PRIMARY KEY, base DOUBLE, low DOUBLE, high DOUBLE",
}
TRUTH_SCHEMA = {
    "user_truth": "user_id INTEGER PRIMARY KEY, is_fake BOOLEAN NOT NULL, pattern VARCHAR, lookalike VARCHAR, group_name VARCHAR",
    "claim_truth": "claim_id INTEGER PRIMARY KEY, is_abusive BOOLEAN NOT NULL",
}


def save(path, schema, tables):
    path.unlink(missing_ok=True)
    with duckdb.connect(str(path)) as con, tempfile.TemporaryDirectory() as tmp:
        for name, columns in schema.items():
            file = Path(tmp) / f"{name}.csv"
            with file.open("w", newline="") as f:
                csv.writer(f).writerows(tables[name])
            con.execute(f"CREATE TABLE {name} ({columns})")
            con.execute(f"COPY {name} FROM '{file}' (HEADER false)")
            print(f"  {name:<13}{con.execute(f'SELECT count(*) FROM {name}').fetchone()[0]:>9,}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--without-d", action="store_true")
    parser.add_argument("--out", type=Path, default=DATA)
    args = parser.parse_args()
    args.out.mkdir(exist_ok=True)
    tables = build_tables(build_accounts(not args.without_d))
    print("promo.duckdb")
    save(args.out / "promo.duckdb", SCHEMA, tables)
    print("truth.duckdb (hidden answers)")
    save(args.out / "truth.duckdb", TRUTH_SCHEMA, tables)


if __name__ == "__main__":
    main()
