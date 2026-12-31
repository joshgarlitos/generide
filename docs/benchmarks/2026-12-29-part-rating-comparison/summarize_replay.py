"""Summarize only verified comparable ratings, keeping every refusal visible."""
import argparse
import json
from pathlib import Path
import random
import statistics as st

import replay_game as replay

METRICS = ("excitement", "intensity", "nausea")


def summarize(completed, expected=replay.EXPECTED):
    if any((k,1) not in completed for k in expected):
        raise ValueError("comparison requires all 50 attempts")
    rows = {k:completed[k,1] for k in expected}
    groups = {}
    for method in ("fitted","ported"):
        submitted = [r for k,r in sorted(rows.items()) if k[1]==method]
        rated = [r for r in submitted if r["status"]=="rated"]
        metrics = {}
        for name in METRICS:
            values = [r[name] for r in rated]
            errors = [r[name]-r["predicted"][name] for r in rated]
            metrics[name] = {
                "mean":st.mean(values) if values else None,
                "median":st.median(values) if values else None,
                "prediction_mean_absolute_error":st.mean(map(abs,errors)) if errors else None,
                "prediction_mean_signed_error":st.mean(errors) if errors else None,
            }
        lateral = [r["measurements"]["max_lateral_gs"]-r["predicted"]["max_lateral_g"]
                   for r in rated if r["measurements"].get("max_lateral_gs") is not None and
                   r["predicted"].get("max_lateral_g") is not None]
        groups[method] = dict(submitted=len(submitted),rated=len(rated),metrics=metrics,
            intensity_gt9=sum(r["intensity"]>9 for r in rated),
            excitement_lt2=sum(r["excitement"]<2 for r in rated),
            nausea_gt7=sum(r["nausea"]>7 for r in rated),
            lateral_g_residuals=dict(n=len(lateral),mean=st.mean(lateral) if lateral else None,
                                    mean_absolute=st.mean(map(abs,lateral)) if lateral else None))
    pairs=[(rows[s,"fitted"],rows[s,"ported"]) for s in sorted({k[0] for k in expected})
           if rows[s,"fitted"]["status"]==rows[s,"ported"]["status"]=="rated"]
    diffs={name:[round(b[name]-a[name],8) for a,b in pairs] for name in METRICS}
    rng=random.Random(72)
    paired={}
    for name,d in diffs.items():
        boot=sorted(st.mean(rng.choices(d,k=len(d))) for _ in range(10000)) if d else []
        paired[name]=dict(mean=st.mean(d) if d else None,median=st.median(d) if d else None,
                          mean_bootstrap_95=[boot[249],boot[9749]] if d else None,
                          ported_higher=sum(x>0 for x in d),fitted_higher=sum(x<0 for x in d),
                          ties=sum(x==0 for x in d))
    f,p=groups["fitted"],groups["ported"]
    tails=("intensity_gt9","excitement_lt2","nausea_gt7")
    rate_ok=p["rated"]>=f["rated"]
    tails_ok=all(p[k]<=f[k] for k in tails) and any(p[k]<f[k] for k in tails)
    median=paired["excitement"]["median"]
    excitement_ok=median is not None and median>=-0.25
    # Incomplete pairs make the tail counts potentially misleading; the
    # approved rule does not turn missing ratings into evidence of quality.
    complete=len(pairs)==25
    decision="propose_ported" if all((complete,rate_ok,tails_ok,excitement_ok)) else "retain_or_defer"
    return dict(submitted=50,archive_attempts=len(rows),all_records=len(completed),
                complete_pairs=len(pairs),groups=groups,paired=paired,
                failures=[dict(seed=k[0],method=k[1],status=r["status"],detail=r.get("detail"),
                               failure_stage=r.get("failure_stage"))
                          for k,r in sorted(rows.items()) if r["status"]!="rated"],
                decision=decision,decision_checks=dict(complete_pairs=complete,
                    verified_rate_no_worse=rate_ok,at_least_one_tail_better_none_worse=tails_ok,
                    paired_median_excitement_within_025=excitement_ok))


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("results",type=Path)
    p.add_argument("--archive",type=Path,default=replay.ARCHIVE)
    p.add_argument("--first-seed",type=int,default=1)
    args=p.parse_args()
    expected={(seed, method) for seed in range(args.first_seed,args.first_seed+25)
              for method in ("fitted","ported")}
    smoke_seeds=(9,22) if args.first_seed==1 else (args.first_seed,args.first_seed+1)
    spec=json.loads((args.results/"manifest.json").read_text())
    if spec["archive_sha256"] != replay.digest(args.archive.read_bytes()):
        raise ValueError("archive hash does not match the manifest")
    completed=replay.load_completed(args.results/"attempts.jsonl",spec,replay.archived_designs(args.archive,expected))
    if not replay.smoke_passed(completed,smoke_seeds):
        raise ValueError("smoke gate failed")
    print(json.dumps(summarize(completed,expected),indent=2,allow_nan=False))


if __name__=="__main__":
    main()
