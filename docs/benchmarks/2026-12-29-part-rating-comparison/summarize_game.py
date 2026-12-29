"""Recompute the #72 real-game statistics from all recorded attempts."""
import collections
import json
import random
import statistics as st
import sys
from pathlib import Path

raw = [json.loads(line) for line in Path(sys.argv[1]).read_text().splitlines()]
final = {(r["seed"], r["method"]): r for r in raw}
assert set(final) == {(i, m) for i in range(1, 26) for m in ("fitted", "ported")}
assert all(r["readback_match"] and r["measurements"] for r in final.values() if r["status"] == "rated")
pairs = [(final[i, "fitted"], final[i, "ported"]) for i in range(1, 26)
         if final[i, "fitted"]["status"] == final[i, "ported"]["status"] == "rated"]
d = [b["excitement"] - a["excitement"] for a, b in pairs]
rng = random.Random(72)
boot = sorted(st.mean(rng.choices(d, k=len(d))) for _ in range(10000))
out = {"attempts": len(raw), "unique": len(final), "pairs": len(pairs),
       "ported_wins": sum(x > 0 for x in d), "fitted_wins": sum(x < 0 for x in d),
       "ties": sum(x == 0 for x in d), "paired_E_mean_gain": st.mean(d),
       "paired_E_median_gain": st.median(d),
       "paired_E_mean_bootstrap_95": [boot[249], boot[9749]],
       "paired_I_median_gain": st.median(b["intensity"] - a["intensity"] for a, b in pairs),
       "paired_N_median_gain": st.median(b["nausea"] - a["nausea"] for a, b in pairs),
       "failed": [{k: a[k] for k in ("method", "seed", "detail", "status")}
                  for a in final.values() if a["status"] != "rated"], "groups": {}}
for m in ("fitted", "ported"):
    a = [x for x in final.values() if x["method"] == m and x["status"] == "rated"]
    out["groups"][m] = {
        "rated": len(a),
        "metrics": {k: {"mean": st.mean(x[k] for x in a), "median": st.median(x[k] for x in a),
                        "mean_absolute_error": st.mean(abs(x[k] - x["predicted"]["ported_" + k]) for x in a)}
                    for k in ("excitement", "intensity", "nausea")},
        "intensity_gt9": sum(x["intensity"] > 9 for x in a),
        "nausea_gt7": sum(x["nausea"] > 7 for x in a),
        "excitement_lt2": sum(x["excitement"] < 2 for x in a),
        "mean_lateral_g": st.mean(x["measurements"]["max_lateral_gs"] for x in a),
    }
print(json.dumps(out, indent=2))
