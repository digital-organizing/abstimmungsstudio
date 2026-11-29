"""Replay voting days to compare settings of the projection fit.

For every federal vote with enough history, the projection is rebuilt from the
votes before it (as ``create_models`` does) and the Gemeinden are revealed in
the order they arrived. Votes ingested live keep their real order; older ones,
imported in one go, get orders drawn from the typical arrival rank on the live
days. Only the yes model is compared: turnout and electorate come from the
final result.

Everything is read from Influx, so it runs anywhere with read access:

    python manage.py replay_predictions --alpha 50 500 2000
"""

import datetime
from collections import defaultdict
from zoneinfo import ZoneInfo

import numpy as np
from django.conf import settings
from django.core.management.base import BaseCommand
from sklearn.decomposition import TruncatedSVD

from abst.predict import fit_ridge
from abst.store import get_influx_client

# A federal vote has results for (nearly) every Gemeinde, a cantonal one not.
FEDERAL_MIN_GEMEINDEN = 2000
HISTORY = 100
EARLY = range(3, 41)
REPORT = (3, 5, 10, 20, 40, 100, 300, 1000)
LIVE_SPREAD_SECONDS = 3600


class Command(BaseCommand):
    help = "Replays federal voting days and compares ridge settings of the projection."

    def add_arguments(self, parser):
        parser.add_argument("--alpha", type=float, nargs="+", default=[50.0, 500.0, 2000.0])
        parser.add_argument("--min-history", type=int, default=60,
                            help="Only test votes with at least this many earlier votes.")
        parser.add_argument("--orders", type=int, default=3,
                            help="Drawn arrival orders per vote without a live order.")
        parser.add_argument("--seed", type=int, default=0)

    def handle(self, *args, **options):
        self.stdout.write("Loading results from Influx ...")
        votes, data = load_federal_results()
        geo_ids = sorted({g for rows in data.values() for g in rows})
        mats = {vid: to_arrays(data[vid], geo_ids) for vid, _ in votes}
        weight_mask = national_mask(geo_ids)

        live = [vid for vid, _ in votes
                if np.nanmax(mats[vid]["t"]) - np.nanmin(mats[vid]["t"]) > LIVE_SPREAD_SECONDS]
        mean_rank = typical_rank([mats[v]["t"] for v in live])
        rng = np.random.default_rng(options["seed"])

        variants = {
            f"{'weighted' if weighted else 'unweighted'} alpha={alpha:g}": (alpha, weighted)
            for alpha in options["alpha"] for weighted in (False, True)
        }
        err = defaultdict(lambda: defaultdict(list))
        worst = defaultdict(list)
        jump = defaultdict(list)

        tested = 0
        for i, (vid, date) in enumerate(votes):
            previous = [v for v, d in votes[:i] if d < date][-HISTORY:]
            if len(previous) < options["min_history"]:
                continue
            tested += 1
            basis = projection([mats[v]["ja"] for v in previous])
            m = mats[vid]
            final = national(m["ja"], m["bet"], m["sb"], weight_mask)
            y = np.nan_to_num(m["ja"], nan=np.nanmean(m["ja"]))

            if vid in live:
                orders = [np.argsort(np.nan_to_num(m["t"], nan=np.inf))]
            else:
                orders = [np.argsort(mean_rank + rng.normal(0, 0.15, len(geo_ids)))
                          for _ in range(options["orders"])]

            for order in orders:
                for name, (alpha, weighted) in variants.items():
                    early = []
                    for k in sorted(set(EARLY) | set(REPORT)):
                        known = np.zeros(len(geo_ids), bool)
                        known[order[:k]] = True
                        weights = m["sb"][known] if weighted else None
                        coef = fit_ridge(basis[known], y[known], weights, alpha)
                        est = y.copy()
                        est[~known] = np.clip(basis @ coef, 0, 100)[~known]
                        e = national(est, m["bet"], m["sb"], weight_mask) - final
                        if k in EARLY:
                            early.append(e)
                        if k in REPORT:
                            err[name][k].append(abs(e))
                    early = np.array(early)
                    worst[name].append(np.max(np.abs(early)))
                    jump[name].append(np.mean(np.abs(np.diff(early))))

        self.stdout.write(
            f"\n{tested} votes, {len(live)} with live arrival order. "
            "Mean absolute error of the national yes share (Pp.) by counted Gemeinden:\n"
        )
        header = f"{'variant':28s}" + "".join(f"{'k=' + str(k):>8s}" for k in REPORT)
        self.stdout.write(header + f"{'max<=40':>9s}{'jump':>7s}")
        for name in variants:
            row = f"{name:28s}" + "".join(f"{np.mean(err[name][k]):8.2f}" for k in REPORT)
            self.stdout.write(row + f"{np.mean(worst[name]):9.2f}{np.mean(jump[name]):7.2f}")


def load_federal_results():
    """{vorlage_id: {geo_id: (ja, bet, stimmberechtigte, first_final_ts)}} and the votes by date."""
    query = f'''
    from(bucket: "{settings.INFLUX_BUCKET}")
      |> range(start: -15y)
      |> filter(fn: (r) => r._measurement == "result" and r.status == "final")
      |> filter(fn: (r) => r._field == "ja_prozent" or r._field == "stimmbeteiligung"
                          or r._field == "anzahl_stimmberechtigte")
      |> group(columns: ["vorlage_id", "geo_id", "_field"])
      |> reduce(identity: {{first: time(v: 0), last: 0.0, n: 0}},
                fn: (r, accumulator) => ({{
                  first: if accumulator.n == 0 then r._time else accumulator.first,
                  last: float(v: r._value),
                  n: accumulator.n + 1}}))
    '''
    fields = defaultdict(dict)
    with get_influx_client(timeout=900) as client:
        for table in client.query_api().query(query):
            for rec in table.records:
                key = (int(rec.values["vorlage_id"]), int(rec.values["geo_id"]))
                fields[key][rec.values["_field"]] = rec.values["last"]
                if rec.values["_field"] == "ja_prozent":
                    fields[key]["t"] = rec.values["first"].timestamp()

    data = defaultdict(dict)
    for (vid, gid), f in fields.items():
        if "ja_prozent" in f:
            data[vid][gid] = (f["ja_prozent"], f.get("stimmbeteiligung"),
                              f.get("anzahl_stimmberechtigte"), f["t"])
    data = {vid: rows for vid, rows in data.items() if len(rows) >= FEDERAL_MIN_GEMEINDEN}

    # The voting day is the day of the first result, Swiss time.
    zurich = ZoneInfo("Europe/Zurich")
    dates = {vid: datetime.datetime.fromtimestamp(min(r[3] for r in rows.values()), zurich).date()
             for vid, rows in data.items()}
    votes = sorted(dates.items(), key=lambda item: (item[1], item[0]))
    return votes, data


def to_arrays(rows, geo_ids):
    out = {key: np.full(len(geo_ids), np.nan) for key in ("ja", "bet", "sb", "t")}
    for i, gid in enumerate(geo_ids):
        if gid in rows:
            for key, value in zip(("ja", "bet", "sb", "t"), rows[gid]):
                out[key][i] = np.nan if value is None else value
    return out


def national_mask(geo_ids):
    """Leave out Gemeinden that are also reported by Zählkreis (as predict.py does)."""
    parents = {gid % 10000 for gid in geo_ids if gid >= 10000}
    return np.array([gid not in parents for gid in geo_ids])


def national(ja, bet, sb, weight_mask):
    voters = sb * bet / 100.0
    m = weight_mask & ~np.isnan(ja) & ~np.isnan(voters)
    return float(np.sum(voters[m] * ja[m]) / np.sum(voters[m]))


def projection(history):
    """Same construction as create_models: 20 SVD components plus a constant."""
    X = np.column_stack(history)
    X = np.where(np.isnan(X), np.nanmean(X, axis=0), X)
    svd = TruncatedSVD(n_components=min(20, X.shape[1]), random_state=42)
    return np.hstack((np.ones((X.shape[0], 1)), svd.fit_transform(X)))


def typical_rank(arrivals):
    n = len(arrivals[0])
    ranks = [np.argsort(np.argsort(np.nan_to_num(t, nan=np.inf))) / n for t in arrivals]
    return np.mean(ranks, axis=0)
