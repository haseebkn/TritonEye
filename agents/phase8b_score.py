"""Paired agreement on provisional reviews. No training or label admission."""

import math
from collections import Counter, defaultdict
from fractions import Fraction
from itertools import product

from agents import hh_hv_blind_return as blind
from agents import hh_hv_metrics as metrics
from agents import phase76_collect as previous

MODES = previous.MODES
PRIMARY = ("Probable vessel", "Possible vessel")
ARTIFACT = "Speckle or imaging artifact"
POOL = {"supported_hv", "defer"}
RADIUS = 10
MIN_DISCORDANT = 10
MIN_CLUSTERS = 5
ALPHA = Fraction(1, 20)


def queues(rows):
    """Check the per-window budget and locked candidates before any comparisons."""
    for r in rows:
        if (
            r["reason"] not in POOL | {"dual", "hh_only", "strong_hv"}
            or type(r["priority"]) is not bool
            or (r["reason"] not in POOL and not r["priority"])
            or len(r["xy"]) != 2
            or any(type(v) is not int or not 30 <= v <= 481 for v in r["xy"])
        ):
            raise ValueError("Invalid frozen candidate")
    q = {m: previous.queue(rows, m) for m in MODES}
    if len(set(q["baseline"])) != len(rows) or len(q["previous"]) != len(q["priority"]):
        raise ValueError("Duplicate peak or unequal workload")
    return q


def compare_window(rows, review):
    if review["coverage"] != "full" or review["verified_empty"] is not None:
        raise ValueError("Full provisional coverage required")
    q = queues(rows)
    pool = {tuple(r["xy"]) for r in rows if r["reason"] in POOL}
    changed = set(q["previous"]) ^ set(q["priority"])
    obs = [o for o in review["objects"] if o["in_support"]]
    centers = [o["center_xy"] for o in obs]
    counts = Counter(
        windows=1,
        outside_support=len(review["objects"]) - len(obs),
        pool=len(pool),
        eligible=len(pool)
        if any(r["reason"] == "defer" for r in rows)
        and any(r["reason"] == "supported_hv" for r in rows)
        else 0,
        promoted=len(changed) // 2,
        demoted=len(changed) // 2,
        changed_windows=int(bool(changed)),
    )
    matches = {}
    for mode, peaks in q.items():
        pairs, contested = metrics._assignment(peaks, centers, radius=RADIUS)
        matches[mode] = {j: peaks[i] for i, j in pairs.items()}
        counts[mode] = len(peaks)
        counts[mode + "_deferred"] = len(rows) - len(peaks)
        counts[mode + "_contested"] = contested
    objects = []
    for j, o in enumerate(obs):
        label = o["classification"]
        if label not in blind.CLASSES:
            raise ValueError("Unexpected provisional class")
        linked = {m: pairs[j] for m, pairs in matches.items() if j in pairs}
        near_pool = any(math.dist(centers[j], pt) <= RADIUS for pt in pool)
        near_changed = any(math.dist(centers[j], pt) <= RADIUS for pt in changed)
        counts["near_pool"] += near_pool
        counts["near_eligible"] += near_pool and counts["eligible"] > 0
        counts["near_changed"] += near_changed
        counts["assigned_changed"] += any(pt in changed for pt in linked.values())
        counts["reviewed/" + label] += 1
        for m in linked:
            counts[m + "/" + label] += 1
        for a, b in (
            ("baseline", "previous"),
            ("baseline", "priority"),
            ("previous", "priority"),
        ):
            outcome = (
                ("both" if a in linked else "gain")
                if b in linked
                else ("loss" if a in linked else "neither")
            )
            counts[f"{a}_to_{b}/{outcome}/{label}"] += 1
        delta = int("priority" in linked) - int("previous" in linked)
        if label in PRIMARY:
            counts["gains"] += int(delta > 0)
            counts["losses"] += int(delta < 0)
            counts["probable_losses"] += int(delta < 0 and label == PRIMARY[0])
        if label == ARTIFACT:
            counts["artifact_delta"] += delta
        objects.append(
            dict(
                id=o["object_id"],
                classification=label,
                matched=linked,
                near_changed=near_changed,
            )
        )
    return counts, objects


def track_gate(group, window, rows, xml):
    """Use the V6 motion, shoreline and uniqueness rule on each frozen queue."""
    forecast = group["forecast"]
    if forecast["primary_radius_m"] != 100 or forecast["sensitivity_radii_m"] != [
        50,
        150,
        250,
    ]:
        raise ValueError("Unexpected track gates")
    q = queues(rows)
    shore = previous.hh.shore
    points = [shore.locate(xml, window[1] + y, window[0] + x) for x, y in q["baseline"]]
    mask = dict(zip(q["baseline"], shore.screen_points(points), strict=True))
    target = previous.target(dict(meta=dict(window=window), forecast=forecast))
    result = {}
    for mode, peaks in q.items():
        records = [dict(peak_pixel_xy=list(pt), shoreline=mask[pt]) for pt in peaks]
        gate = previous.association.evaluate(forecast, window, records)
        near = [
            pt for pt in peaks if mask[pt]["keep"] and math.dist(pt, target) * 10 <= 100
        ]
        result[mode] = dict(
            decision=gate["decision"],
            unique=near[0] if len(near) == 1 else None,
            by_radius=gate["open_water_peaks_by_radius_m"],
            nearest_m=gate["nearest_open_water_m"],
        )
    return result


def paired(passes):
    """Average within vessel first. Enumerate signs of vessel means exactly."""
    vessels = defaultdict(list)
    voyages = set()
    total = Counter()
    informative = 0
    for p in passes:
        c = p["counts"]
        total.update(c)
        vessels[p["vessel"]].append(c["gains"] - c["losses"])
        if c["gains"] + c["losses"]:
            informative += 1
            voyages.add((p["vessel"], p["voyage"]))
    if not 2 <= len(vessels) <= 7:
        raise ValueError("Unexpected number of vessel clusters")
    effects = {k: Fraction(sum(v), len(v)) for k, v in sorted(vessels.items())}
    observed = sum(effects.values())
    n = len(effects)
    nonzero = sum(bool(x) for x in effects.values())
    tails = sum(
        sum(s * x for s, x in zip(sign, effects.values(), strict=True)) >= observed
        for sign in product((-1, 1), repeat=n)
    )
    tail = Fraction(tails, 2**n)
    loo = {k: (observed - v) / (n - 1) for k, v in effects.items()}
    discordant = total["gains"] + total["losses"]
    adequate = discordant >= MIN_DISCORDANT and nonzero >= MIN_CLUSTERS
    guards = dict(
        no_probable_losses=total["probable_losses"] == 0,
        preserve_unique_tracks=total["track_losses"] == 0,
        no_extra_artifact_matches=total["artifact_delta"] <= 0,
        positive_pooled_net=total["gains"] > total["losses"],
        positive_each_omission=min(loo.values()) > 0,
        sign_flip=tail <= ALPHA,
    )
    decision = (
        "inconclusive"
        if not adequate
        else (
            "eligible_for_independent_replication"
            if all(guards.values())
            else "retain_reference"
        )
    )
    return dict(
        decision=decision,
        adequate=adequate,
        guards=guards,
        discordant=discordant,
        informative_passes=informative,
        informative_voyages=len(voyages),
        nonzero_vessels=nonzero,
        vessel_balanced_net_per_pass=float(observed / n),
        vessel_net_per_pass={k: float(v) for k, v in effects.items()},
        leave_one_vessel_out={k: float(v) for k, v in loo.items()},
        one_sided_sign_flip=dict(tail=tails, assignments=2**n, p=float(tail)),
    )


def summarize(windows):
    """Keep pack-local IDs nested. Pool counts by acquisition, voyage and vessel."""
    groups = {}
    roles, strata, voyages, vessels = (defaultdict(Counter) for _ in range(4))
    total = Counter()
    for w in windows:
        v, voyage, group = w["vessel"], w["voyage"], w["group"]
        item = groups.setdefault(group, dict(vessel=v, voyage=voyage, counts=Counter()))
        if (item["vessel"], item["voyage"]) != (v, voyage):
            raise ValueError("Conflicting pass membership")
        c = Counter(w["counts"])
        if w["role"] == "track":
            track = w["track"]
            for mode in MODES:
                c[f"track/{mode}/{track[mode]['decision']}"] += 1
            c["track_losses"] += int(
                any(
                    track[m]["unique"] is not None
                    and track[m]["unique"] != track["priority"]["unique"]
                    for m in ("baseline", "previous")
                )
            )
        for bucket in (
            total,
            item["counts"],
            roles[w["role"]],
            strata[w["stratum"]],
            voyages[(v, voyage)],
            vessels[v],
        ):
            bucket.update(c)
    return dict(
        total=total,
        workload_reduction={
            m: total[m + "_deferred"] / total["baseline"] if total["baseline"] else None
            for m in MODES
        },
        by_role=dict(roles),
        by_stratum=dict(strata),
        by_pass=groups,
        by_vessel=dict(vessels),
        by_voyage=[
            dict(vessel=v, voyage=j, counts=c) for (v, j), c in sorted(voyages.items())
        ],
        comparison=paired(groups.values()),
        labels_admitted=0,
        verified_empty=0,
        precision=None,
        recall=None,
        promoted=False,
    )
