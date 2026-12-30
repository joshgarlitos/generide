# generide devlog

A running record of decisions, surprises, and things I learned building this. Newest entries at the top.

---

## 2026-12-30: Verify the game test, then compare the rating models

The headless OpenRCT2 check was measuring the wrong train settings in some runs and could not find valid station access for one archived design. The train-setting fix in PR #86 checks the values the game actually uses. The station-access fix in draft PR #89 tries different station tiles, checks the action result and verifies both buildings. Seed 22 fitted now rates without changing the track.

In a controlled replay of the identical 50 candidate layouts, every design rated. The ported-selected designs had 5/25 intensity ratings above 9 versus 20/25 fitted, and 0/25 excitement below 2 versus 6/25 fitted. Median paired excitement was unchanged. The result supports proposing ported as the default, not automatically changing it. See [verified replay and reproduction instructions](benchmarks/2026-12-30-verified-rating-replay/README.md).

The lesson: an independent oracle must verify the measurement conditions as well as the output. A test setup refusal is not a failed ride; never count it as a zero or hide it. Keep the same versioned test environment for both models. Guest operation, lateral G calibration and catalog preview accuracy remain separate problems.

---

## 2026-10-25: The simulator let trains coast for free, and the oracle was running a different train

An evolved ride (seed 123, 120 pieces) that `physics.simulate` called complete stalled in my park, in the last third of the track. The cause was the speed model. It took the same small amount of speed off at every speed, about 0.07 m/s². The game takes `velocity / 4096` plus `velocity² / total train mass` off every tick (OpenRCT2 v0.5.3, `Vehicle.TrackMotion.cpp`). At 18 m/s that is 0.41 m/s² for the two-car train the file exports. So the old model charged six times too little at speed, and the search lengthened the ride with about 100 coasting pieces after its one real drop, because length earns rating points and coasting looked free.

I read the formula from the game's source and checked it against the game's own log before changing anything. On the seed circuit's flat coast the game logged a deceleration of 357 units a tick at 783k units, and the formula with the 7 cars the game ran (mass 3500) gives 191 plus 166, which is 357.

Three things the traces showed that I had not expected:

- **The oracle runs a different train.** The plugin asks for 2 cars and the game ignores it and runs 7. A train that weighs 3500 loses far less to the squared term than the exported 1000, so the oracle completes the seed 123 ride (minimum speed 7.5 m/s on piece 109) while the same ride stalls with 2 cars, on piece 101 in the simulator. `OracleResult.cars_per_train` now reports the count the game built, not the count requested.
- **The oracle was not refusing bad rides.** Three of five saved evolved rides came back `placement_failed` ("in the way"). The 2026-08-29 entry below concluded the API cannot place pieces the way a loaded design is placed. It can: `trackplace` takes `isFromTrackDesign`. With it true those rides build and rate, and rides that built before rate identically. It is the default now. My first reading of the failure was that the validator should reject close crossings, which would have forbidden rides that work in the park.
- **The flat starter loop completes.** The game runs `create_simple_circuit()` at about 2 m/s, falling to 1.7 over a lap. The old simulator stalled it on piece 5, and the docs called it the standard "buildable but not runnable" example. It is not one. A loop long enough to coast to a stop (`station_length=30`) is.

What changed: `rct2/coasting.py` holds the drag, piece lengths and the coast step, and both `physics.trace` and `construction.energy_stall_index` call it. A flat charge per piece could not stay conservative once drag grows with speed (16 of 657 stalling tracks still passed at 0.25 a piece), so the quick check now walks speed the same way and cannot name a different piece. Four recorded game traces are in `tests/data/game_traces/`, taken with `score_track(trace_every_ticks=5)`.

How well it matches: mean speed error against the game is under 2% on the seed circuit and the flat loop, 8% on an 80-piece ride and 9% on the seed 123 ride, with the worst single piece 20% to 25% off on hills (the game's train is seven cars long and smooths a hill that the simulator treats as a point). Rating drift from the new speeds is under 0.15 on any rating for the three rides I could run (fit and port both).

Open, found on the way and not fixed:

- The game covers a flat tile in about 8 ticks, which is 2.4 to 2.75 m in the simulator's speed units, not the 4.36 that matches the game's reported ride length. Drag distance uses a fitted 0.6 of the piece length. Why the game moves more track per tick than its formula gives is unexplained.
- The same factor shows up in the lift. The game's lift runs at 1.96 m/s, not the 2.2 assumed, and covers a lift piece in 2.85 m against the simulator's 4.55 (0.63, the same ratio). So `ride_time` is too long (87 s against 71 s for the seed 123 ride) and the simulated lift takes about 1.4 times as long. Fixing it changes time-based ratings, so it needs its own calibration pass.
- `construction._energy_issues` still uses the old flat friction for its reachable-height check. It can only be too loose now.
- Exported rides carry 2 cars and the oracle cannot change its 7, so the oracle cannot confirm a stall for the train the player will ride. The simulator is now the better check for that.

Not done: a train-length setting in the web form and CLI (the default is the 2 cars the file exports), re-running benchmarks and re-evolving. The plan is `docs/plans/2026-10-25-1526-fix-train-drag-and-close-crossings-plan.md`.

---

## 2026-10-11: The lift hill can move, so rides can turn before the climb

The generator kept breaking out of tight sites, and it never tried a layout like station, curve, lift, curve. The cause was a shortcut in the search and not a rule of the game: the part-based genome pinned the station at part 0 and the lift hill at part 1, and mutation and crossover only worked from part 2 on, so nothing could ever sit between the station and the hill. A hand-built `station, turn, hill` track already passed the construction and physics checks. The plan is `docs/plans/2026-10-11-1900-feat-free-ride-layout-plan.md`. This is the first slice of it.

What changed:

- The hill is still in every ride exactly once, but it can sit anywhere after the station. Mutation can insert parts directly ahead of it, crossover picks cut points so each child takes exactly one hill, and the random starting tracks now put it after zero to three other parts. `free_hill=False` pins it at slot 1 again and reproduces the old seeded runs exactly.
- A "move the hill" mutation exists, but only runs with a site turn it on. See the measurements below for why.
- A ride whose climb is stolen by a smaller climb ahead of the hill is scored as before: a stall and an energy shortfall, a penalty and not a rejection. The new tests pin that on both scorers (`PhysicsFitness` is the one the benchmark uses; the proxy's missing-lift penalty can never fire, which was already a known limitation).
- With a site, a run now returns two rides: the best one a train can finish, and the best one that fits the site even if the train would stall. The second is written next to the first with a `-fits` suffix, kept in the run record, and shown in the web UI with the label "Best fit, not playable: the train stalls". When there is no playable ride, the fitting ride is still written and the run says so.
- `run_benchmark.py --site-file` runs any saved site next to the canned ones. `tests/data/site-14x14.json` is the tight test site from the plan.
- `tools/train_probe.js` and `docs/train-length-spike.md` are written for the train-length check. **They have not been run against the real game**, so every finding in the write-up says "not run".

How it was measured: `ga_parts`, 2,000 evaluations per run, scored by the ported ratings. The baseline is the code at 48c29b0 with the hill pinned. The after numbers are the code at bdb502a. Each number is 25 seeds, no-site numbers are 50 seeds (seeds 1 to 50), and the raw results are in `benchmark_results/` (not tracked).

| site | pinned hill | hill free |
|---|---|---|
| L shape | 100% | 100% |
| blocked centre | 88% | 100% |
| downhill | 100% | 100% |
| 14 by 14 open square | 0% | 92% |

Those are the share of runs whose best ride fits the site; the fits-and-usable column is identical in every row. The 14 by 14 square is the site that started this: no ride with the hill right after the station can fit it, and now 23 of 25 runs fit it with a ride a train finishes.

Two things differ from what the plan assumed. First, the blocked-centre baseline is 88% at the full protocol, not 40%. The 40% came from the earlier 5-seed, 800-evaluation run, which was too small to trust, so the rise there is smaller than the plan expected. Second, freeing the hill cost ordinary rides some quality until I found why.

No site, 50 seeds:

| | median excitement | mean | runs below 3.5 | best |
|---|---|---|---|---|
| hill pinned | 4.365 | 4.24 | 3 | 4.60 |
| hill free, with the move-the-hill mutation | 4.325 | 3.95 | 9 | 4.52 |
| hill free, no varied random starts | 4.32 | 4.03 | 7 | 4.64 |
| hill free, no move-the-hill mutation | 4.355 | 4.24 | 3 | 4.68 |

The median barely moved in any row, which is why the first 25 seeds looked fine. The move-the-hill mutation tripled the share of runs that get stuck near 2.1 (a short ride that never builds up), and the mean fell by 0.29. Without it the no-site numbers match the pinned search, and the best run is higher. But that mutation is also what fits the 14 by 14 square: without it, 1 run in 25 fits (4%) and the blocked-centre ride is only usable 72% of the time. So the move-the-hill mutation is on for runs with a site and off for runs without one, the fallback the plan allowed for. The final numbers above are from that setup.

On the plan's quality bar, "median excitement not below today's": the median is 4.355 against 4.365, a difference of 0.01 with a 95% interval of -0.065 to +0.055 over 50 seeds, so it is not distinguishable from equal, but it is not literally above. I am calling that met and have said so on the pull request so it can be overruled.

Smaller findings from the work:

- Moving the hill almost never gives a closed loop on its own. Of 629 candidate slots across 31 genomes, 34 closed, mostly by moving the hill past straight pieces. Mutations that change a genome fell from 54 to 30 of 300, while closed crossover children rose from 28 to 44 of 600. Random starting tracks close 0 times in 400 either way, so they are scaffolds the search repairs.
- `generate_ride` refuses a track with an energy shortfall, so a stalled ride cannot go through it. The command line's own exporter writes it, which is why the "fits" ride can be saved.
- Seeded pins changed because the search draws different random numbers: the seeded run in `tests/test_fitness.py` (213.0 over 52 pieces for the proxy, 51.78 over 54 for the physics scorer) and the two output digests in `tests/test_evolve_coaster.py`. I re-recorded them after the quality check passed. One test that follows a single seed around a blocked block passed on 5 of 8 seeds both before and after, so it now tries seeds 1 to 5.
- I dropped one planned test, "a later stall scores higher than an early one". On the layouts I built, the score does not rise with the stall position, because the longer layout carries more energy-shortfall issues, so the test would pin something that is not true.

Still open from the plan: whether the move-the-hill mutation could be made safe for runs without a site (it would make the code simpler), and the train-length probe, which the owner has to run with the game.

---

## 2026-10-11: The ride view shows the space it has to fit

A verdict of "fits the site" is hard to trust when you cannot see the site, so the isometric view now draws it. Give a run a site and the picture of its best ride shows the ground under the ride: usable tiles as a faint grid, blocked tiles hatched, ground that stands higher than where the ride starts as blocks with walls, and a dashed outline on every ride tile that breaks the site. A small key under the picture names the hatching and the dashes, so nothing depends on colour alone, and the heading says whether the ride fits.

Two choices worth writing down. The picture draws only the tiles within four of the ride, so a 60 by 60 site does not shrink the ride into a corner, and drawing a site adds about a fifth to the picture's size, where a no-site picture is exactly what it was. And the picture draws the heading the fit check picked, the same one the "place at" line reports, because drawing the site at a different heading than the verdict would be the most confusing thing this view could do.

The local web UI draws the site for any run that has one. The browser demo's result code takes a site too, but the page has no way to give it one yet, so nothing changes there until the painter exists. I checked the picture in a real browser on an L-shaped patch with a hill and a blocked block, and it reads the way I wanted. I did not add a browser test: the seeded library the tests use has two runs and the compare tests count on that, and a render test already pins every mark.

---

## 2026-10-10: Designing a ride to fit a space, phase 1

I wanted to point at a space in a park and get a ride that fits it, so the request now carries a site: which tiles are free, how high the ground is, and where the first station piece goes. The plan is `docs/plans/2026-10-09-0326-feat-site-aware-ride-fit-plan.md` and the tracking issue is #78. This is phase 1 of three: the core, plus a spike I have written but not run.

What changed:

- `rct2/site.py` holds the site and the one check for whether a ride fits it: tiles outside the site, on blocked tiles, or under the local ground, with the station's entrance and exit counted on the side the export puts them (the first version scored the better of the two sides, which could approve a ride whose exported entrance sat on a blocked tile; the code review caught that). The tool tries all four headings and reports the best, so a poor guess at which way the ride faces cannot make a workable space look unfit.
- Both fitness classes take a site. With one, the width, depth and minimum-height checks are replaced by graded penalties, each kind capped above the most a ride can earn from its rewards. The cap is there for the reason in the genome-bloat note: an uncapped penalty on a hard site would keep rewarding longer rides that try to dodge it.
- The command line has `--site`, the web form has a Site file setting, the run keeps its own copy of the site, and the result says whether the ride fits, how many tiles broke it, and where to place it. It states what it did not check: station flatness, the path to the entrance, and clearance above ground.
- With no site, nothing changed. I recorded the fitness scores and a seeded run before touching `fitness.py` and pinned them in tests, and the existing byte-for-byte output digests still pass.

The first fit-rate measurement, from `python run_benchmark.py --sites --methods random ga_parts --seeds 5 --evaluations 800`. "Fits" is the tile check alone; "fits and usable" also needs the ride to build and complete.

| site | method | fits | fits and usable |
|---|---|---|---|
| L shape | random | 80% | 0% |
| L shape | ga_parts | 100% | 100% |
| blocked centre | random | 80% | 0% |
| blocked centre | ga_parts | 40% | 40% |
| downhill | random | 20% | 0% |
| downhill | ga_parts | 100% | 100% |

Random search "fits" often only because its tracks are tiny, and none of them are usable, so the usable column is the honest one. The weak spot is the blocked centre: the part-based search starts from a hill circuit that runs straight through the block, and 40% over five seeds at 800 evaluations is a low floor. Five seeds per cell is a small sample. The plan has the owner set the floor for this number before phase 2, and a tuning pass (population, generations) comes first if it is too low.

What I have not done: the park-read probe (`tools/park_probe.js`) and its write-up (`docs/park-read-spike.md`) exist, but nothing has run against the real game, so every finding in that document says not run. Whether a saved park can supply a site at all is still the biggest open question, and the place-at wording ("facing east") has not been checked in the game. 834 tests pass.


---

## 2026-10-07: A browser test for the local UI's isometric view, and a pause button

Two gaps from the isometric view were open: only the in-browser page had a Playwright test, and a train that loops for longer than five seconds had no pause control for viewers without a reduced-motion setting.

**The local UI test.** `demo/playwright.config.mjs` now starts two servers: the demo's static server, and `python3 generide_web.py` on port 8778 (`WEBUI_PORT` overrides it). `demo/tools/seed_webui_library.py` clears a throwaway `GENERIDE_HOME` and writes two finished runs from `manic_miner_test.td6`, built the way `saved_run` in `tests/test_webui.py` builds one, so no evolution runs. `demo/tests/webui.spec.mjs` covers turning, a moving train, reduced motion with Play lap and keyboard focus, and the compare screen's single control pair. Movement is judged by hashing a screenshot of the svg 1.5 seconds apart, not by the animation clock. I checked the tests can fail by commenting out `unpauseAnimations()` in `run()`: the moving-train and Play lap tests failed and the turning and compare tests still passed, as they should. `.github/workflows/demo.yml` needed no change because it already runs `npx playwright test` from `demo/` after the build, and Playwright starts both servers.

**The pause button.** For viewers without reduced motion, `iso-view.js` adds a Pause train / Resume train button (`aria-pressed`, always mounted so focus stays on it). Reduced-motion viewers keep Play lap. Two choices I made and the owner can change: the paused state lasts for the screen, and turning the view or a new best ride draws the new picture at rest while the button still says Resume train. Resume carries on from where the train stopped, except for a picture that never started, which starts from the station. The button is its own commit, so dropping the feature is one revert. One wording risk: the label changes and `aria-pressed` changes too, so a screen reader may announce "Resume train, pressed". I followed the brief; a fixed label with only `aria-pressed` would avoid that.

What I measured and what I assumed:

- **Measured.** `pytest`: 760 passed in 73.5 s. The demo's new pause test took 22.6 s including the engine run. The full `npx playwright test` run before the last test edit took 2.9 minutes for 19 tests.
- **Assumed.** Only Chromium again. Reduced motion is emulated. I did not run the two-server setup on GitHub's runner, so the first CI run is its real test.
- **Not done.** The subagent-based simplify and review skills could not dispatch reviewers here, so I read the diff myself looking for faults instead.

---

## 2026-10-07: A refresh of the knowledge docs after the isometric view

I read `STRATEGY.md`, `CONCEPTS.md`, the README, the roadmap, and the two notes in `docs/solutions/` against the code after the isometric view merged, and fixed what had gone out of date. Nothing in the strategy's purpose, positioning, boundaries, or track rationale changed. I only corrected two facts: the Rendering and fit track now names the isometric view and where it shows, and the oracle metric now says the web UI and `--oracle-calibrate` can reach the oracle even though no number is tracked.

`CONCEPTS.md` gained entries for the isometric view, view angle, train, track path, page version, and ride bar. The genome bloat note still said `ideal_length` is 80 and that PR 58 was open, and it cited line numbers that had moved, so it now says the value was 80 then and is 100 in the code (the 2026-09-13 entry), and points at functions instead of lines. The train animation note called PR 74 open. The README test count is 760, from `python3 -m pytest -q` (75 seconds), and its screen descriptions say isometric view where they said plan, since the page no longer shows the plan.

---

## 2026-10-06: An isometric view of a ride, with a train

The best ride so far now draws as an isometric picture, from any of four quarter-turn angles, with a train that laps the track at the simulation's speeds. It replaces the top-down plan on the local web UI's run and compare screens and on the in-browser page. The plan is `docs/plans/2026-10-04-1519-feat-isometric-ride-view-plan.md`, and the work is in [#74](https://github.com/joshgarlitos/generide/pull/74).

![Manic Miner in isometric view](assets/manic-miner-isometric.svg)

The first piece of work was a rough render of the Manic Miner fixture (89 pieces, 15 x 18 tiles, 22 height units), looked at before anything else was built. Two things changed after I saw it. Every station piece now draws in the station colour, because only the first tile was marked. Manic Miner has two stations of four pieces each with one flat piece between them, which matches the two-station finding in the 2026-08-29 entry, so the gap in the yellow is in the file and not a drawing bug. The support columns went from two per piece to one, fainter.

What I measured and what I assumed:

- **Slope angle (assumed, checked by arithmetic).** A height unit is a quarter tile in the game's geometry, so the 25 and 60 degree pieces draw at 26.6 and 63.4 degrees. The physics uses its own meters (`HEIGHT_UNIT_M` 0.75 against `TILE_M` 4.36), which imply 19.0 and 54.0 degrees. The picture follows the piece names, and the train's speeds still come from the physics.
- **Lap proportions (measured).** The train spends 38.8 percent of a lap on lift and station pieces, which is the share `physics.trace` gives for Manic Miner. The simulated lap is now 93.3 seconds, with 36.2 on lift and station. The plan said 65.7 seconds, which predates the length calibration in #69. The picture takes the share from the trace, so it follows whatever the trace says.
- **Cost (measured).** One Manic Miner picture is about 134 KB. Four angles render in 24 ms in CPython. The browser page's timed smoke runs took 16.0 s and 19.0 s for the defaults and 24.0 s and 26.1 s for the slowest settings on two runs in headless Chromium, against 17.9 s and 26.0 s before this change and a CI limit of 41 s. The spread between runs is larger than any difference the pictures add.
- **Not measured.** Only Chromium. Reduced motion was tested through emulation, not on a device with the setting on.

The train was the part that took work. It moves by an SVG animation along the track path, and two things made it sit still without any error. The default `calcMode` ignores the per-piece timing, so it needs `linear`. And a picture inserted by script does not start its animation until it has been laid out and restarted, so one drawn on a tab that is not showing yet never starts on its own. The animation clock kept advancing while the train stood still, which is why it took screenshots a second apart to see it. The page now starts the train when the picture becomes visible. The details are in `docs/solutions/ui-bugs/`.

Still to do: a free-orbit view, colouring the track by speed or marking the lift hill, drawing the lean of banked turns, and keeping the train behind a hill it passes behind. It is drawn over the whole track today.

---

## 2026-10-03: generide in the browser, and how big a run fits in 30 seconds

Someone who finds generide through my portfolio can't see it do anything without cloning it, making a virtual environment, and starting a server, and most of them don't own RollerCoaster Tycoon 2, so the in-game half is out of reach anyway. This build puts a page on GitHub Pages that runs generide's own engine in the visitor's browser: pick a few settings, press Go, watch a Mine Train evolve, download the `.td6`. The plan is `docs/plans/2026-10-03-1617-feat-try-in-browser-plan.md`.

The engine was already standard library only, which is the whole reason this works. The page loads [Pyodide](https://pyodide.org) (CPython compiled to WebAssembly) in a Web Worker, unpacks the real `rct2/` package into it, and calls `rct2/demo.py`, a small module that builds a run exactly the way `evolve_coaster.py` does for `--genome parts --fitness physics`. No engine code changed. Pyodide is copied from a pinned npm package into the site at build time rather than loaded from a CDN, so the page depends on nothing else being up.

The numbers that decided the run size, all with default settings unless noted:

- **Same ride in the browser and the CLI.** A Pyodide run (seed 123, 4 generations of 8) writes a `.td6` whose SHA-256 matches CPython's exactly (`d0f288e069a54179…`). A test also pins `rct2/demo.py` to `evolve_coaster.py` byte for byte under CPython, using the command the page prints. That made it safe to measure ride quality in native Python, which is about twice as fast.
- **Time, in Pyodide under Node** (median of 3 seeds, worst in brackets):

  | Size | Defaults | Slowest allowed (60 x 60, station 12) | Small (12 x 12, station 2) |
  |---|---|---|---|
  | 20 x 20 | 11.0 s (12.2) | 15.1 s (15.5) | 12.4 s (12.5) |
  | 25 x 25 | 20.8 s (20.9) | 25.9 s (26.8) | 23.6 s (23.9) |
  | 30 x 30 | 28.2 s (28.4) | 38.3 s (42.2) | 34.1 s (35.0) |

  Loading Pyodide and importing the engine took 2.7 s on top.
- **Ride bar** (the default ride builds, finishes the circuit, and has at least one drop): 10 of 10 seeds at 20 x 20, 30 x 30, and 40 x 30, and 20 of 20 at 25 x 25.

Every size passed the ride bar, so time decided it. 25 generations of 25 is the largest size where even the slowest settings the page allows finish under 30 seconds, so the footprint and station maximums (60, 60, and 12, tighter than the local web UI's 250 and 20) could stay where they were. The default seed is 2, the most exciting of the 20 at that size (5.37 estimated excitement, 3 drops); the median was 5.04. In headless Chromium the page's own timed runs took 17.9 s for the defaults and 26.0 s for the slowest settings here, and 19.9 s and 27.0 s on a GitHub Actions `ubuntu-latest` runner. The publish workflow fails, and so does not deploy, when either run takes more than 41 s, the runner's slower time plus 50%.

Two things worth remembering:

- Stopping a run kills the worker. Python running synchronously in a worker can't read a message mid-run, and the shared-memory interrupt Pyodide offers needs cross-origin isolation headers GitHub Pages can't send. So every time the best ride improves, the worker sends the whole ride (pictures, stats, `.td6` bytes), and Stop just keeps the last one and starts a fresh worker for the next run.
- `tests/test_physics.py`'s recorded-reference cases fail in this cloud container (Python 3.11 on Linux) in the last digit of airtime and vertical g, with none of this change applied. They pass in CI on Python 3.9. Floating-point results can differ by platform in the last bit, which is exactly why the browser-versus-CPython byte check above mattered before trusting the quality numbers.

Not measured: Firefox and Safari run WebAssembly at different speeds than V8, so the 30-second figure is a Chromium number.

---

## 2026-09-30: Stopping a run the page didn't start, without risking someone else's process

Two things the web UI's code review left open (PR #64): the page could only Stop a run it had launched itself, and a run record still marked `running` after the machine restarted could get stuck that way forever, since the only liveness check was whether its pid was alive, and pids get reused.

Both trace back to the same gap: a pid alone does not prove which process it names. The fix is one fingerprint, captured once and checked twice. `runrecord.create_run` now records `ps -o lstart= -p <pid>` (the process's start time, stable and cheap) alongside the pid. `_repair`, which already downgraded a dead-pid `running` record to `interrupted`, now also downgrades one whose live pid's current fingerprint no longer matches the one captured at creation, which is exactly what a reused pid looks like. That closes the stuck-forever case: an interrupted run stops blocking new page runs and can be deleted again.

The stop-from-the-page case needed the same check used the other direction, before signaling instead of after observing. `runrecord.can_signal` requires a positive match, not just an unproven one: no captured fingerprint, or `ps` failing right now, refuses rather than guessing. That asymmetry is deliberate. Getting the repair check wrong in the unverifiable case just leaves a display saying "running" a beat longer, so it defaults to trusting liveness, same as before this existed. Getting the stop check wrong could send SIGTERM to a stranger's process, so it defaults to refusing. `Supervisor.owns()` still handles a page-started run; `signal_stop` is the fallback for everything else, a terminal run included, and the page's Stop button and its Ctrl-C note were already wired to a `stoppable` flag, so making that flag accurate was the entire UI change.

`ps` is one more thing shelled out to, alongside the OpenRCT2 binary itself, so this stays inside the standard-library constraint. It's present on macOS and Linux (CI's own), so the tests exercise the real thing rather than a stand-in.

---

## 2026-09-27: A web page to drive it, and a record of every run

Until now the only way in was `evolve_coaster.py` and its twenty-odd flags, and the only way to judge a ride was to copy it into the game, restart, build it, and ride it. I've installed rides that turned out to be duds that way. This build puts a page in front of all of it (`python generide_web.py`): a request form that explains every setting, a live view of the run, a result with a plan, a side profile, and stats, a check in the headless game, install under a chosen name, and a library where any run can be rerun with one change and compared with the original. The plan is `docs/plans/2026-09-27-0936-feat-web-ride-workbench-plan.md` (issue #63).

The piece everything else sits on is the run record. Every run, from the page or the terminal, now writes a folder under `~/.generide/runs/` with its request, one line of progress per generation, the full track every time the best ride improves, and whatever happened to the result afterwards. The page starts runs by launching the CLI as a child process with a run id it picked, then just reads the record the CLI writes, so a terminal run shows up in the library exactly like a page run. The improvements log keeps whole tracks rather than scores, so a replay of how a ride evolved can be built later without collecting anything new.

A few things worth writing down:

- The side profile needed per-piece data that `physics.simulate()` computed and threw away. I pulled the energy walk out into `physics.trace()` and rebuilt `simulate()` on top of it, so the picture and the numbers next to it cannot disagree. Before touching it I recorded `simulate()`'s output for the sample ride and fifteen other tracks, completed and stalled, and the rebuilt version matches all of them exactly. The first version made `simulate()` twice as slow, because it built a frozen dataclass per piece; switching the point type to a NamedTuple got that to 1.5 times, which is about 1% of a whole physics-scored run. The CLI's exported `.td6` for a fixed seed is byte for byte what it was, pinned by a test.
- Stopping is cooperative. `evolve()` and `evolve_parts()` take a stop check they consult once per generation, and the CLI turns Ctrl-C and SIGTERM into it, so Ctrl-C in a terminal and Stop on the page both end with the best ride exported and the run saved as stopped early. A second Ctrl-C still quits at once.
- `oracle.score_track` wrote its plugin into the game's real plugin folder before launching the game, outside the cleanup block, so a missing or broken game binary left the plugin behind. It now cleans up on a failed launch too, and takes the game's location from `GENERIDE_OPENRCT2_BINARY` at call time.
- The first install-name sanitizer turned `../../etc/passwd` into `.. etc passwd`, a name starting with dots, because it stripped leading dots once and then trimmed spaces. The test for it caught that before it shipped.
- The fitness curve and the empty-state picture never painted the background rectangle the dark theme recolors. On a light page nobody could tell; on a dark one the title turned light over a light background and vanished.

Time left and the "stopped improving" notice are the two numbers I expect to retune. Time left is the mean of the last 10 generation times, shown as "estimating" for the first 3, because genomes grow over a run and a whole-run average reads short. The notice shows once the best score has held for 20 generations and a quarter of the planned run. Both live in `rct2/runrecord.py` as constants. I haven't watched enough real runs through the page to move them yet.

Still to do by hand: check a finished ride in the real game, install it under a template name, restart OpenRCT2, and find it under Mine Train. The tests cover the logic with a fake game, and the page was walked through in Chromium in light and dark mode and at phone width, but the real game only exists on my Mac.

---

## 2026-09-13 — ideal_length was tuned to the wrong population

Went back to close out issue #43, which had been sitting open since the ideal_length raise from 50 to 80 back in August: that number came from the median across all 204 shipped designs in `data/calibration.csv`, every ride type the game ships mixed together. This project only builds Mine Trains. Filtering the same data down to just Mine Train Coasters (`ride_type == 17`) gives four real designs -- Calamity Mine at 142 segments, Gold Rush at 104, Manic Miner at 89, Runaway Mine Train at 82 -- and every one of them was still longer than the 80-segment ceiling I'd been rewarding tracks up to. I'd tuned the number to the wrong population the whole time.

Raised `ideal_length` to 100, which sits above the two shorter real designs and eases (without removing) the penalty on the two longer ones. Also raised `generate_random_track_parts`'s separate `max_length` from 30 to 50, since it had never been touched when `ideal_length` moved in August and was capping the very first, randomly-generated slice of each run's population well short of even the old ceiling.

The one thing I made myself check before shipping it: this raises the ceiling on exactly the reward mechanism the genome-bloat fix from a few days ago (2026-09-07) had to cap in the first place. Widening a cap that was just added to stop runaway growth is the kind of change that deserves a second look, not blind trust that the earlier fix generalizes. So I ran the exact tight-footprint reproduction from that fix, before and after this change, at the same seed: genome length still plateaued around 50-56 segments both times, nowhere near the hundreds-of-segments runaway the original bug produced. Per-generation time crept up a little (1.80s to 1.89s), which makes sense -- a wider reward window means tracks are allowed to run a bit longer before the penalty bites -- but nothing like the bloat pattern reopening.

A code reviewer also flagged something I hadn't considered: `generate_random_track_parts` is the same function both fitness paths call to build generation 0, so raising `max_length` reaches the physics-based scoring path too, not just the cheap geometric one I'd been testing against. I ran that comparison too and it came back a non-issue -- 124 seconds before, 125 after, for 100 generations -- because `PhysicsFitness` never had an `ideal_length`-shaped reward to widen in the first place; only the initial population's random slice is affected, and that washes out.

Net result at the default 30x30 footprint: the evolved track's length went from 82 segments to 98, much closer to what a real Mine Train actually runs, with no drop in construction validity.

---

## 2026-09-07 — Asking for a smaller ride broke something invisible on a normal-sized one

Wanted to see whether the generator could handle a genuinely tight footprint, not just the default 30x30 box, so I ran the exact same evolution at 10x20. It didn't hang — it looked like it hung, which is a different and more interesting failure.

The first false lead: piping the run's output through `tail` and killing it showed zero progress lines, which reads exactly like a process stuck before its first generation. It wasn't. Python fully buffers stdout when it isn't attached to a terminal, and a plain `kill` never flushes that buffer, so "no output" here meant "no output I could see," not "no output happened." Running the same command with `python3 -u` to a real file showed the loop working from generation zero.

So it wasn't stuck, it was just getting slower and heavier every generation, and eventually that's indistinguishable from stuck if you don't wait long enough. I built a small instrumented version that logged the population's average genome length alongside timing, and the shape of it was unambiguous: average length climbing from 38.6 to 97.3 segments by generation 68, still accelerating, and per-generation time climbing right alongside it.

The actual mechanism took three pieces landing on each other. `repair_circuit()` only ever appends segments to close an open loop — it's never had a way to shrink one, and that's fine when it rarely needs to run. A tight footprint means it runs constantly, and needs more segments each time to route around a smaller box. And `ProxyFitness` already capped its length reward at `ideal_length`, but I'd never noticed that the elevation, turn, and variety rewards weren't capped the same way — so a padding segment past that point kept earning reward for every hill or turn it happened to contain, which outweighed the much smaller over-length penalty by a wide margin. Nothing was actually selecting against a track that kept growing. Two correct, narrow pieces of logic combined into a hole neither one has on its own.

The fix is one line: score elevation, turn, and variety the same way length already was, over `segments[:ideal_length]` instead of the whole list. Reran the exact failing case afterward — same seed, same tight box — and average length now plateaus around 50-58 instead of climbing, holding steady the entire way through 250 generations. That run finished (it never had before) and produced a real, valid 56-segment track that loads and plays.

The rating gap it produced was expected, not a symptom of anything wrong: 10x20 scored excitement 2.37 against the 30x30 ride's 5.27, with a shorter, slower, lower ride to show for it. Less floor space is less room for the height and speed that ratings are actually measuring. This is PR #58, and it's the first entry in a new `docs/solutions/` writeup, the first thing this project has tried to make searchable for itself instead of just narratable.

---

## 2026-09-07 — Wiring the oracle in, without letting it touch the wheel

Wrote up the plan, ran it through doc review, then implemented, reviewed, and shipped opt-in oracle calibration sampling for `evolve_parts()` (PR #57). Every N generations, the best individual — and less often, the worst construction-valid one — gets sent through the real headless OpenRCT2 oracle, and the result lands in a new JSON-lines log next to the run, not anywhere near fitness or selection. `evolve()`'s selection pressure is exactly what it was before; the only observable difference from turning this on is a `--oracle-calibrate` flag and a log file.

Two things came out of the review that mattered. Worst-individual sampling only checks whether the proxy fitness's low ranking holds up against the real game, which is a narrower claim than the "rejected-candidate insurance" idea in `docs/research-plan.md` — that's a real gap, deliberately deferred rather than solved here. And the reviewer flagged that `evolve_parts()` grew from 9 parameters to 14 for this, when a `progress_callback`-based extension point (or a `benchmark.py`-style separate scoring pass) could have kept the GA loop's own signature untouched. That reverses a decision I'd already settled during planning, so I left it flagged instead of unwinding it mid-review — worth revisiting if this loop grows another feature or two.

Ran a real, non-mocked smoke test against the actual headless oracle and it worked end to end: a valid rated result, a correctly shaped log line. Then generated an actual ride from it (`generide-demo.td6`, 100 generations, default 30x30 footprint) and loaded it in-game myself: Excitement 5.27 (High), Intensity 7.16 (High), Nausea 4.34 (Medium). First time this project's own numbers and the game's numbers for the same ride are sitting in front of me at once.

---

## 2026-08-29 — The oracle's placement failure wasn't the track's fault, and neither was my first fix

The entry below this one left open why the oracle failed to place the same
evolved track you'd just ridden successfully, at piece 66, "Mine Train
Coaster 1 in the way." Chased it down, and it took two wrong turns to get
there.

First wrong turn: I found the actual collision. Piece 38 and piece 66 both
sit on the same tile, 2 height units apart, and our own collision check in
`geometry.py` only ever compared tiles for exact equality, so it never
flagged it. OpenRCT2's own source for the Mine Train, `.Heights = { 21, 24,
4, 7 }` in `MineTrainCoaster.h`, gives a clearance height of 24 raw z-units,
3 in this project's height units. I wrote a fix that made two tiles on the
same (x, y) collide whenever they're closer than 3 height units apart, not
just identical, and it passed every test including the real Manic Miner
fixture's zero-collision check.

Then I noticed the actual problem with shipping it: you had already
successfully built and ridden this exact file. If the game really rejects a
2-height-unit crossing, it should have rejected it for you too, not just for
the oracle. That contradiction was the tell that the fix was solving the
wrong layer.

Reading `TrackPlaceAction.cpp` settled it. The clearance check takes a
`_fromTrackDesign` flag, and when it's set, the check is told to ignore
collisions with the ride's own ID entirely, specifically because a real
coaster crossing itself is normal and expected. Loading a saved design, the
way every real player does, sets that flag. The oracle builds piece by piece
through the scripting API's own trackplace action, which doesn't, so it
enforces clearance against its own already-placed track when the real game
never would.

So the 3-height-unit clearance constant is real, but applying it inside our
own collision check was wrong; it would have started rejecting or penalizing
tracks that are actually completely fine to play, which is the opposite
direction of the mistake this project exists to catch. Reverted `geometry.py`
back to exact-cell matching, which was already correct for what it's
supposed to check. The oracle's piece-by-piece build being stricter than
real design loading is now written down as a known limitation in
`oracle.py`, unfixed, since the scripting API doesn't appear to expose
anything equivalent to `_fromTrackDesign`.

Nothing shipped wrong here, but it easily could have. The save-and-check
step against your actual play session is what caught it.

---

## 2026-08-29 — The "two length scales" theory was wrong; it's one simulation running short

Saved the good-ride-seed123 track as a design from inside the game after
riding it, which bakes the game's own computed header into the file the way
every real design in `calibration.csv` already has. Loading it to add that
row surfaced a mistake from earlier today.

The ride window displays length and drop height in feet: 2,017 ft and 39 ft
for this ride. The saved file's header stores 616 and 16 (raw height units,
16 x 0.75 = 12.0). Converting the displayed feet to metres lines up almost
exactly with both: 2,017 ft is 614.8 m against a stored 616, 39 ft is 11.9 m
against a stored 12.0. That's the header field genuinely being metres, which
is what its name and the `# meters` comment on `td6.Ride.ride_length` already
said, and what I overrode a few hours ago on one data point.

So the "two incompatible length scales" fix from the entry below this one was
diagnosing the wrong thing. `ride_length_m` is metres whether it comes from a
real file's header or from `physics.py`'s simulation. What's actually true:
`physics.py` underestimates the real distance. Header-vs-simulated on the
real Manic Miner gives a ratio of 1.43; header-vs-simulated on this unrelated
evolved track gives 1.45. Two different tracks landing within two points of
each other is a systematic shortfall in the simulation's distance math, not
noise, and not a units bug. `ratings.py`'s comments and `docs/research-plan.md`
are corrected to say that instead.

Net effect on the actual work: still correct not to wire `requirement_length`
into evolution's own scoring yet, since a track scored by `physics.py` right
now would still fail this check earlier than the real track would. What
changed is what fixes it: not a conversion factor, `physics.py`'s distance
calculation itself.

The calibration row went in clean, since `calibration.extract_row` reads the
same real header fields as every other row: 114 segments, 5.4/6.9/4.3,
matching the in-game 5.21/6.97/4.31 within normal read-to-read variance.

---

## 2026-08-29 — First real ride, and the brake bug that nearly wasn't caught

Loaded a track evolved with the default settings (100 generations,
population 50, part-based genome, seed 123) and hit a stall almost
immediately: a block brake sitting on a plain straight, no turn or drop near
it, killing the train's speed for no reason. `physics.py` has never modeled
what a brake does to a train, so nothing during evolution ever weighed
against inserting one, and `mutations.py` had brakes in the same bucket as
plain flat track for insertion. Pulled them out of that bucket
(`SIMPLE_SEGMENTS`) until physics can price them properly; that's the
cheap fix, issue #35 is the real one.

Re-ran with the fix. The result actually rated in-game:

    Excitement 5.21 (High), Intensity 6.97 (High), Nausea 4.31 (Medium)

against the calibration set's real Mine Trains (Calamity Mine 7.40/7.10/5.40,
Gold Rush 6.10/7.00/4.70, Manic Miner 6.10/6.50/4.10, Runaway Mine Train
2.80/2.70/1.80). It lands inside that range on every axis rather than below
it, and intensity is within a few hundredths of Gold Rush's. First time a
generide track has been rated by the game and come out competitive with a
real shipped design instead of noticeably worse.

Max lateral g came back at 2.69, above every real Mine Train in the
calibration set (all at or under 1.6). Whether that's a rough turn worth
fixing or a live data point for issue #41 isn't settled; recorded here so
it doesn't get lost.

Running the oracle against the same segment list to get a second, automated
read failed at piece 66, a flat segment, before it could rate anything. This
is the first time the oracle has tried a full evolved track from the parts
genome rather than a hand-verified real design, so it's an open question
whether that's a footprint issue, an elevation mismatch on this specific
piece, or something else. Not chased down today.

---

## 2026-08-29 — The station test, and a second bug it turned up on the way

The previous entry left one thing unverified: whether the bare-ground rebuild
of Manic Miner reads low because it has two stations where the real ride's
rating math only credits one. Ran it.

Took the real Manic Miner's exact segment list, the same one behind every
number in the last two entries, and changed nothing about the track except
the piece types at the second station's four tiles, from station pieces to
plain flat track. Same geometry, same drops, same turns, one fewer station.
The oracle scored the two-station version at 3.12 / 3.48 / 2.55, matching the
08-23 entry exactly, and the one-station version at 6.19 / 7.03 / 5.08. The
game itself confirms the station count changed: `GENERIDE_STATIONS|count=2`
for the original, `count=1` for the edit. Excitement on the one-station
version lands within two percent of the file's own stored 6.10, intensity
within eight percent, nausea within nineteen.

So `requirementLength` was firing exactly as suspected: it tests
`ride.getStation().SegmentLength`, station zero alone, not the ride's total
length, and a two-station rebuild was only ever getting credit for half its
circuit. This never touched an evolved track's own score, since everything
this project generates is single-station, but it meant every comparison
against the real Manic Miner as a benchmark was measuring our tracks against
a number that was itself wrong.

`ratings.py` now implements the check: a `requirement_length` entry in the
`MINE_TRAIN` table at threshold 370 (`0x1720000 >> 16`, the same fixed-point
shift already used for the speed requirement), read from `MineTrainCoaster.h`
off a live OpenRCT2 checkout at `/Users/joshgarlitos/Documents/OpenRCT2`.
`test_requirement_length_halves_every_rating` pins it the same way the
drop-height requirement is pinned, one unit either side of the threshold.

### The second bug, found while checking whether 370 was safe to add

**Superseded same day.** The "two scales" read below turned out wrong; see
the 2026-08-29 entry above this one, "First real ride," for the corrected
version. `ride_length_m` is metres from both callers. The real gap is
`physics.py` underestimating the game's own measured distance, not a unit
mismatch.

Before wiring the threshold in, I checked what it would do to a track scored
through the evolution loop rather than through a real file's header, since a
minimum bar of 370 clearly wouldn't be a no-op the way `bonus_length`'s very
generous cap of 6000 has always been. It stalled here: `inputs_from_header`
(tests, calibration) feeds `ride_length_m` from a real `.td6`'s stored
`ride_length` field, and `inputs_from_stats` (the path that scores every
evolved track during a run) feeds it from `physics.py`'s simulated distance
in metres. Those are not the same scale. Driving both off the exact same real
Manic Miner segment list gives 691 game-units against 482 simulated metres, a
ratio of about 1.43 that has not been checked against a second design.

`bonus_length`'s threshold of 6000 is so far above either scale that no real
coaster has ever tripped it, which is exactly why this had never surfaced.
`requirement_length`'s 370 sits inside the range both scales actually produce
for a normal-length coaster, so it is not a no-op in either direction: fed
raw simulated metres, it would set a stricter bar than the game's real one,
roughly 370 metres instead of the true equivalent of somewhere near 258. The
check is now implemented and tested against the header path, where the units
are already correct. It is not wired into `inputs_from_stats`, and the field
carries a comment saying why, until the metres-to-game-units ratio is
calibrated the way lateral g was, against more than one design.

---

## 2026-08-29 — The port was not the thing that was wrong

Six days ago I wrote that our ported rating calculation reads 1.5x to 1.8x
high against the game, called it the highest-value thing in the project to
fix, and put that in the research plan. Checking it properly says the
opposite.

The evidence I had was one comparison: the game rated our bare-ground rebuild
of Manic Miner at 3.12 / 3.48 / 2.55, and the port, fed the game's own
measured stats, returned 4.80 / 6.40 / 4.09. One data point, one direction.

Running the port against every shipped Mine Train we have stats for, using
the ratings the game itself recorded for each:

| design | stored E/I/N | port E/I/N | port ÷ stored |
|---|---|---|---|
| Runaway Mine Train | 2.80 / 2.70 / 1.80 | 2.07 / 2.68 / 1.68 | 0.74 / 0.99 / 0.93 |
| Manic Miner | 6.10 / 6.50 / 4.10 | 4.52 / 6.29 / 3.79 | 0.74 / 0.97 / 0.92 |
| Gold Rush | 6.10 / 7.00 / 4.70 | 4.77 / 6.94 / 4.15 | 0.78 / 0.99 / 0.88 |
| Calamity Mine | 7.40 / 7.10 / 5.40 | 4.66 / 6.67 / 4.13 | 0.63 / 0.94 / 0.76 |

Intensity is within 1 to 6 percent on all four. Nausea is 8 to 24 percent
low. Excitement is 22 to 37 percent low. That is not a port reading high, it
is a port reading low on exactly the axis where we skipped terms: proximity
(0.33) and scenery (0.26) are excitement-only, and sheltered adds a little to
all three. The original diagnosis was right and I talked myself out of it on
one data point.

I also checked the arithmetic rather than only the outputs. Our
`gforce_ratings` is equivalent line for line to upstream's
`ride_ratings_get_gforce_ratings`, and every coefficient in our table matches
`MineTrainCoaster.h`. There is no bug of the kind I went looking for.

### So the odd one out is the rebuild, not the port

Double the bare-ground rebuild's ratings and you get 6.24 / 6.96 / 5.10
against the shipped 6.10 / 6.50 / 4.10. Excitement lands within 2 percent,
intensity within 7. That is the shape of a single missed halving, not a
scattered modelling error.

We skip exactly one requirement, `requirementLength`, and it is the only one
whose input is per-station. Our rebuild has two stations, so the circuit's
length is split between them, and the check reads station zero alone.

The comment in `ratings.py` says that field is "a station-platform measure we
do not model". That is wrong. `Ride::getTotalLength()` sums `SegmentLength`
across stations to get the ride's total length, so it is track length per
station, and track length is something we do model. I have not corrected the
comment yet, because the fix and the claim should land together with a test
in the game behind them.

**The test that settles it** needs a machine with OpenRCT2: rebuild Manic
Miner with one station instead of two and see whether the rating roughly
doubles. If it does, the oracle needs to match a design's station layout, or
at minimum report when a requirement fired.

### Two traps found while reading the source

`RatingsMultipliers = { 50, 30, 10 }` sits in `MineTrainCoaster.h` looking
exactly like a rating multiplier. It is not. It feeds ride *value* in money.
Anyone porting from that header will reach for it.

`RideRatingsApplyAdjustments` runs after the intensity penalty and applies the
vehicle object's own multipliers plus an air-time term. We do not implement
it. Both only add, so neither explains a gap in either direction, but it is a
real hole and it is not written down anywhere else.

### The lesson, which is the same one as the lateral-g entry

Two readings that agree are not a fit. One reading that disagrees is not a
finding. Both times the mistake had the same shape: a single measurement, a
tidy story built on it, and the story written into the plan before anything
checked it against the rest of the data we already had on disk.

---

## 2026-08-27 — A plan view, and the reason the first one came out solid black

Until now the only way to see a track was to load it in OpenRCT2. That is a
slow loop for a question as small as "did the hill survive this run?", and it
is the reason the devlog has no pictures in it after fourteen entries.

`rct2/render.py` draws two things from data we already had. `render_track`
gives a top-down plan, one square per occupied tile, shaded light to deep
olive by height. `render_fitness_history` gives the best fitness per
generation. `evolve_coaster.py --render` writes both next to the `.td6`.

![Manic Miner as a plan view](assets/manic-miner-plan.svg)

That is the real Manic Miner. The dark column is the lift hill, the outlined
square is where the station starts, and the footprint reads 15 by 18 tiles,
which is what the devlog has said about this ride since the day we measured
it. Getting the same answer from a completely different direction is the
cheapest confirmation the tracer is right that we have had.

### Why the first render was a black rectangle

The existing RLE diagram styles itself with CSS variables, so I did the same:
`fill:var(--e3)`, with the palette defined in a `<style>` block and a
`prefers-color-scheme` override for dark mode. Every tile came out solid
black.

CSS variables only resolve where the stylesheet survives. The RLE diagram
gets inlined into a page on the site, so its `<style>` is right there. A
standalone `.svg` in a GitHub repo does not get that: GitHub strips `<style>`
out of SVGs entirely, and a fill of `var(--e3)` with nothing defining `--e3`
falls back to black.

The fix is to write the light colours straight onto each element as
presentation attributes, so the file is correct anywhere, and keep the
stylesheet for the dark overrides only. CSS beats a presentation attribute
wherever the stylesheet does survive, so inlining it in a page still gets
dark mode. There is a test pinning this, because "renders fine in the tool I
happened to check" is exactly how it shipped black the first time.

The second thing worth pinning: where a track crosses over itself, the same
tile appears twice at different heights. The higher one has to win or a
crossing reads as the tunnel rather than the bridge.

### One bug found by writing the caller

`evolve_coaster.py` bound `stats` to the evolution result and then rebound it
to the physics result partway down, so the run's fitness history was
unreachable by the time anything wanted to draw it. Renamed the second one.
Nothing was broken by it before, because nothing had ever asked for the
history after that point.

---

## 2026-08-23 — The oracle rates Manic Miner, and a reading of the gap that did not hold

Ran the oracle against the fixture on a machine with the game installed. It
came back `status=timeout` with the train still moving at full speed, which is
the confusing failure: nothing was wrong with the track.

`timeout_ticks` defaulted to 2000, which is 50 seconds of game time. The game
measured this ride at 83 seconds. The budget was shorter than the ride, so a
ride that ran perfectly was reported as a failure, and every track over about
50 seconds hit the same wall. The stall detector could never have caught it,
because a train running a long circuit is not still.

Raising it to 12000 rated the ride immediately:

    3.12 / 3.48 / 2.55, against the 6.20 / 6.50 / 4.20 the file stores

The default now comes from the track instead of a constant, budgeting four
times our own predicted ride time plus two minutes, with a floor. The margin
is free on a ride that works, because the read loop stops the moment a rating
arrives, and a genuinely stuck train is caught by the stall detector well
before the backstop. Too long beats too short here by a wide margin.

### What the game measured, next to what we predict

| stat | game | our physics |
|---|---|---|
| highest drop | 10 | 10 |
| number of drops | 6 | 6 |
| max speed | 37 mph | 37.8 |
| average speed | 14 mph | 16.4 |
| ride length | 710 | 482 m |
| ride time | 83 s | 65.7 |
| total air time | 2.37 | 1.57 |
| max +ve vertical g | 2.67 | 2.33 |
| max −ve vertical g | −0.86 | −0.51 |
| max lateral g | 1.55 | 1.35 |

Drop height and drop count land exactly, speed is within a mile an hour, and
the g-forces are all somewhat low, negative vertical worst at −0.51 against
−0.86. Ride length is not comparable as printed, since the game's 710 is in
its own units against our 482 metres.

### The finding that changes the plan

**Superseded on 2026-08-29.** The conclusion below, that the port reads high
against the game, did not survive checking it against the other shipped Mine
Trains. The measurements in this entry are still good; the reading of them is
not. See the 2026-08-29 entry.

Feed the game's own measurements through our ported rating calculation and it
returns 4.80 / 6.40 / 4.09. The game, on the same track with the same stats,
returns 3.12 / 3.48 / 2.55. The port reads 1.54x, 1.84x and 1.60x high.

That inverts the standing explanation. The story until now was that the port
is missing three excitement bonuses that read the surrounding park, so a track
built on bare flattened ground would score lower than the same design in a
park full of scenery and tunnels. That is still true, but it cannot explain
this gap, because those bonuses only add. The port is already above the game
before any of them are counted, so adding them widens the gap rather than
closing it.

Swapping our simulated stats for the game's barely moves the port, 4.63 to
4.80. So our physics is not the main error either. Something in the port's own
arithmetic or coverage is, and it is worth more than another search method
right now, because every method comparison in the benchmark harness is scored
by this port.

Ruled out already: the per-vehicle multiplier. The game ran 12 cars across 3
trains where the port assumed 2 per train, and sweeping `cars_per_train` from
1 to 6 moves excitement by 0.14 total and leaves intensity and nausea
untouched.

The ratios are not uniform, 1.54 / 1.84 / 1.60, which argues against a single
missed requirement check, since those divide all three by 2 together. The
uneven split points at a term that weights the three ratings differently.

One caveat on the comparison: the game does not report total drop height, so
that one input to the port came from our own simulation rather than from the
game. Everything else is the game's number.

### A smaller thing found on the way

`ridesetvehicle` rejects every argument shape tried, which #52 already
documented, so the ride runs on the game's defaults. The plugin reads the real
configuration back and prints it, but nothing parsed that line, so the result
reported the single train we asked for while the game had actually run three,
12 cars in total against the 2 we requested. Anything calibrated against that
would have been calibrated against a ride that never existed. The result now
carries what actually ran.

---

## 2026-08-22 — Making the game the judge of a benchmark run

The part-based genome took the median score from 0.92 to 1.87, and making the
lift hill a mandatory part took it to 4.33, within 0.03 of what the same model
gives a real shipped Mine Train. Every one of those numbers came from the
ported rating model, which is also the model every method searches against, so
what they really say is that the parts GA is better at satisfying
`rct2/ratings.py` than the flat GA is. Whether it builds better rides is a
different question and the benchmark harness had no way to ask it. The oracle could read the game's own ratings, but nothing called it:
`RunResult` carried `real_excitement` and its two siblings behind a comment
saying they would be filled in later.

`judge_results` fills them now, for every run that already passed the
buildable-and-completed gate. `rescore` does the same to a saved results file,
which is the reason the harness stores full segment lists instead of derived
stats. A comparison that cost an hour of search can be re-judged for the price
of the judging alone, so the runs already on disk can get a verdict from the
game without re-running anything. `run_benchmark.py --oracle` judges a fresh
run, `--rescore <file>` judges an old one, `--oracle-top N` limits it to the
best N per method, and the summary prints the game's columns beside the ported
model's rather than replacing them. The gap between those two columns is the
thing worth reading.

Two details that are less obvious than they look. A track the oracle did not
rate leaves the real columns empty instead of taking a zero, because a stalled
train and a ride the game scored badly are different answers and collapsing
them would quietly punish exactly the candidates worth investigating. And a
scorer that hands back the wrong number of judgements now raises rather than
letting `zip` truncate, since a dropped track would shift every later
judgement onto the wrong run and the numbers would still look plausible.

### A branch I should have looked for first

I built this on `main` and then found PR #52 sitting open, five days old,
rewriting the same oracle I had just spent the session rewriting. It had
already found and fixed the bug I had written up as a suspicion. Placement
heights were inferred from `nextPosition`, every "Invalid height!" retried 8
units higher and succeeded, and the error compounded for the rest of the ride.
That branch drives heights from our own elevation table instead, and it runs
the real Manic Miner end to end in about ten seconds.

So I threw away my version of that file. Mine was written in a container with
no OpenRCT2 and no RCT2 data, reasoning about what the game would do; theirs
was debugged by asking the game. What is left here is the harness wiring,
which #52 does not touch, and it calls `oracle.score_track` rather than
anything I added, so it works the same on either branch and merges in either
order.

The batching and stall screening I wrote are gone with the rest. Batching is
still worth having, and it belongs behind `score_track`'s own interface on top
of the fixed oracle rather than bolted onto the harness. The stall screen
turned out to be redundant anyway, because `evaluate_result`'s existing gate
already refuses to judge a track that does not complete its circuit.

The lesson is cheap to state and I paid full price for it: check open pull
requests before starting, not just open issues and the default branch.

---

## 2026-08-16 — The game rejected a ride that passed every check we have

Loaded yesterday's generated coaster into OpenRCT2 and it would not build:
"Can't construct this here... Too steep for lift hill."

The Mine Train's chain lift only climbs 25-degree track. Yesterday's hill
climbed on 60-degree pieces, because 60-degree pieces reach a given height in
fewer tiles and tiles are what `repair_circuit` has to undo. Nothing in
`construction.py` knew the lift had a maximum steepness, so the ride passed
validation, exported cleanly, and failed at the only checkpoint that counts.

The fix separates the two halves of a hill, which turn out to have different
rules. The climb carries the lift, so it is restricted to 25-degree pieces
(`LIFT_CAPABLE_SEGMENTS`). The drop carries no lift and has no limit, so it
keeps the 60-degree pieces, which is where the speed and the excitement were
coming from anyway. A height-10 hill grew from 8 tiles to 10, and
`create_hill_circuit` sizes its far straight from the hill's length, so it
still closes at every height. Ratings barely moved: 4.51 excitement on the
ported model against 4.43 for the version that would not build.

`validate_construction` now reports `lift_too_steep`, so this specific failure
cannot reach the game again.

### The part worth sitting with

The headless oracle did not catch this, and could not have. It builds track
without ever setting the chain lift flag, so no lift rule can fire in it. Two
things follow. It cannot catch lift errors, which is the class of error that
just cost a day. And any rating it returns is for a ride with no lift at all,
which on most of our tracks means a train that never leaves the station, so
"the oracle is our ground truth" is not yet true in the way the research plan
assumes. Setting the lift flag is now a prerequisite for wiring it in, not a
refinement afterwards.

Running the oracle on the hill circuit also turned up "Invalid height!" on two
pieces, which it silently retried 8 z-units higher and then continued. I guessed
our elevation table was wrong. It is not. `context.getAllTrackSegments()` hands
back the game's own geometry for all 350 pieces, and its `beginZ`/`endZ` values
match `segments.py` on every piece checked, at 8 game z-units per height unit.
The real cause is a per-piece flag the game exposes as `startsHalfHeightUp`,
which is what the oracle's own docstring already suspected. The retry is
correct behaviour, not a symptom. Guessing from placement logs when the game
will simply tell you was the mistake.

### What this says about the order of work

Three checks now exist and they do not overlap the way I assumed:
`construction.py` knows the rules we have written down, `physics.py` knows
whether a train gets round, and only the game knows the rest. Every number in
yesterday's benchmark came from the first two. The ride still would not build.
Getting the oracle genuinely in the loop moved from "highest-value next step"
to "the thing standing between us and knowing whether any of this is real."

---

## 2026-08-15 — Making the big drop a part instead of an accident

The part-based genome landed and beat the piece-based one, and breaking its 25
benchmarked runs down by score showed the next move sitting in plain sight.
The scores were not spread out. Three runs built a drop of 8 height units or
taller and scored 3.74, 3.84, and 3.85. The other 22 topped out at a drop of 4
and scored between 1.90 and 2.10. Nothing landed in between.

That gap is one of the game's own rules. RollerCoaster Tycoon divides all three
ratings when a ride's highest drop is under 8 units, so a run either builds one
tall drop and roughly doubles its score, or it does not and sits near 2. It was
happening 3 times in 25 because a tall drop had to assemble itself out of
individually chosen climb pieces that all happened to land in a row.

So the drop stopped being something the search discovers and became something
every genome has: `construction.build_hill(height)` returns a climb and its
matching descent as one inseparable unit, part 1 of every genome, directly after
the station. A new mutation raises or lowers it by one step. Crossover cuts
start past it, so each child keeps exactly one hill and never inherits a second
one competing for the single chain lift.

### The result

25 seeds, 2,000 evaluations, same harness and same in-loop scorer as the run
that motivated it:

| | median E | best | worst | median drop | cleared 8 | median mph |
|---|---|---|---|---|---|---|
| ga (piece-based) | 0.92 | 1.95 | 0.44 | 2 | 0/25 | 16.7 |
| ga_parts before | 1.87 | 3.85 | 0.45 | 2 | 3/25 | 22.6 |
| ga_parts after | 4.33 | 4.60 | 2.04 | 18 | 25/25 | 36.5 |

Reliability stayed at 100% and diversity went from 88% to 100%.

For scale: the real Manic Miner scores 4.63 on this same ported model, and the
best run here is 4.60 at 88 pieces, 370m, 8 drops and 38mph against the real
ride's 89 pieces, 481m, 6 drops and 36mph. Worth being careful about what that
does and does not say. Our port reads 4.63 on a ride the game itself scored 6.2,
because three excitement-weighted bonuses are not ported and they score the
scenery and surroundings rather than the track. Both numbers above come off the
same ruler, so the comparison is fair, but the ruler is known to be short. The
headless oracle is what settles it.

### Two things that were not the plan

**Steep pieces turned out to be a closure constraint, not a flavour choice.**
The first version built hills from 25-degree slopes, which need 12 tiles to
reach height 10. A hill is a straight run, and every tile of it is displacement
that `repair_circuit` has to walk back on an 8-segment budget. 60-degree pieces
reach the same height in 8 tiles. The steeper drop being more exciting is a
bonus; fitting at all is the reason.

**The flat oval stopped working as a seed.** Dropping an 8-tile hill into
`create_simple_circuit` pushes the endpoint 8 tiles from home, past what repair
can close, and mutation went to 0 closed circuits out of 30. Raising the repair
budget did not help at 8, 12, 16, 20 or 24, which matches the 2026-08-09 finding
that a bigger budget is not the lever it looks like. `generate.create_hill_circuit`
is the fix: the same stadium loop with the hill sharing the station's straight
and the far side lengthened to match. It closes, it validates, and unlike the
flat oval a train actually completes it. Back to 30 out of 30.

Also fixed on the way past: mutations that delete or swap parts were moving
existing slope runs to elevations they had never been checked against, digging
below ground. The assembled track is now re-checked as a whole rather than
trusting the per-run filter.

### What the remaining two runs say

The distribution is bimodal, 23 runs at 4.19 or better and 2 at about 2.05, and
the two stragglers are not failing on drop height. They clear it at 10, along
with the speed and drop-count requirements. They fail the fourth requirement,
negative g: they reach -0.03g against a -0.10g threshold, where the good runs
reach -0.30g. A minimum-height hill has a crest too gentle to throw anyone out
of their seat. That is the same shape of problem this entry solved, one
requirement over, and the same shape of fix is available.

---

## 2026-08-10 — Lateral g: a two-point fix that didn't survive more data, and the real fix it led to

Issue #41 started from one number: a ride we generated and loaded in-game measured 1.37g lateral, and the model predicted 0.76g. Two things feed lateral g, the fitted coefficient and the turn-radius estimate, and the first attempt guessed radius.

### The fix that looked right and wasn't

Our ride and `manic_miner_test.td6` both hit their worst lateral g on the same piece, a 3-tile turn modeled as a 1.5-tile radius. Both readings, solved backward, implied something closer to 1.0 tile. Averaging two points that agree feels like a fit. It shrank the radius and moved on.

Then I found the original game install still has all 205 shipped designs on disk (`~/Library/Application Support/Steam/.../RCT Classic.app/Contents/Resources`), not just the 7 we knew we could simulate from `data/calibration.csv`. Checked the radius change against those same 7, minus 2 that stall on our simulation the way Doubledrop always has. Implied radius across the 5 that ran ranged from 0.83 to 2.0 tiles. No single value fit more than one or two of them. The original 1.5 had the lowest total error of anything tried, including my new 1.0. Two points agreeing was luck, not signal. Reverted.

### What the fuller data actually said

Of those 5 designs, the two whose worst turn happens to be banked, Manic Miner and Penguin Paradise, were both underpredicted even at the original radius. The three with a plain worst turn were close. That split by itself was the tell: it's not the radius, it's the flat credit subtracted for a turn that leans.

Solved each banked design for the credit that reproduces its real value, radius and coefficient both held at their original values: Manic Miner implies 0.29g, Penguin Paradise implies 0.16g. Averaged to 0.226, replacing the old 0.67. Checked back through the real simulator, not hand arithmetic: Manic Miner now predicts 1.35g against real 1.28 (was 0.98, error went from -0.30 to +0.07), Penguin Paradise predicts 1.85g against real 1.92 (was 1.41, error from -0.51 to -0.07).

### What this doesn't fix

The ride that started this. It has no banked turns at all, so the credit never touches it. It still predicts 0.76g against the real 1.37g, unchanged. Its worst turn also runs at 7.67 m/s, well under the 14-21 m/s range every one of the 5 real designs' worst turns ran at. A model that's purely linear in speed will underpredict hardest exactly where speed is lowest if the real game's per-piece factor isn't purely proportional to speed either, which is a plausible next place to look and wasn't chased today.

So issue #41 is half addressed. Banked turns are meaningfully more accurate against two independent real designs. The specific ride that motivated the issue is exactly as wrong as it was before, for a reason that's now at least named rather than unknown.

---

## 2026-08-10 — The benchmark harness from the research plan

`rct2/benchmark.py` and `run_benchmark.py` implement the measurement design from `docs/research-plan.md`: a method is any function of the shape `(rng, max_evaluations) -> segments`, so a new search method registers the same way `method_random` and `method_ga` do, without the harness needing to know anything about how it spends its budget.

Every result goes through one gate before it gets a score: not construction-valid and not completing the circuit means no ported rating, full stop, regardless of what the raw stats look like. That gate exists because of a specific mistake from 2026-08-09, where a track the game would reject for going underground still got reported at 5.03 excitement. `evaluate_result` makes that mistake structurally impossible rather than something to remember to check.

Results save to JSON with the full segment list, not just derived stats, so a saved run can be re-scored later, a new rating model, the headless oracle, without re-running the search. Reliability (fraction valid and completed) and diversity (fraction of results that are physically distinct shapes, not fraction of distinct exact segment lists) are computed alongside quality rather than added later, since the plan's diversity goal only means anything if it was tracked from the first run.

A 5-seed, 400-evaluation smoke test confirms the plumbing: random search gets 0% reliability at that budget, matching what `docs/architecture.md` already says about random search rarely closing a circuit at all, and GA gets 80%. Not a real comparison, the plan calls for 25 seeds and a much larger budget before any number here is trustworthy, just confirmation nothing is broken.

---

## 2026-08-09 — Four quick wins, two of which worked, and the reason the other two didn't

Tried four cheap changes aimed at the plateau around 2.4 estimated excitement. Two worked and are committed. Two made things measurably worse and were dropped. The interesting part is that both failures have the same cause, and it is not the cause I expected.

### What worked

**Mutations can no longer dig below ground.** `_build_slope_run` chose "up" and "down" with equal odds regardless of where the track currently was, so at ground level a mutation could excavate a drop rather than climb to one. Digging is cheaper for the search to find, because climbing needs a chain lift and enough speed to get up there, while a hole is free. Once big drops started scoring highly, every run at a high rating weight produced tracks the game rejects for going underground. Runs now carry the current elevation and a floor, and filter out any option that would cross it, including the closing path that brings the run back to flat.

**`ideal_length` raised from 50 to 80.** It sat below the 25th percentile (62) of the 204 shipped designs, whose median is 82. Fitness was penalising tracks for growing past a length shorter than three quarters of what the game itself ships.

Together these produced construction-valid tracks clearing the game's 8-unit drop threshold, which nothing had managed before.

### What didn't

**A bigger repair budget.** Repair is the step that adds pieces to reconnect a track after a change breaks its loop. The cap was 8 pieces, which is close to what an 8-unit hill needs, so I expected raising it would let taller hills survive to be scored. Tried 8, 16, 24, 32 across three seeds each:

| budget | mean highest drop | est. excitement |
|---|---|---|
| 8 | 9.3 | 3.16 |
| 16 | 2.0 | 2.06 |
| 24 | 3.3 | 1.13 |
| 32 | 6.0 | 2.77 |

The default was best and every increase was worse. My guess is that a bigger budget lets more badly-cut tracks get patched into something whole but shorter, where a small budget fails the repair and the unmutated parent survives instead. That guess is unverified.

**Seeding evolution from the real Manic Miner track.** This should have been the easy win, since the CLI already supports it and the real ride starts at 4.53 on our estimate against 0.4 for the flat oval seed. Instead the score fell to 1.98, worse than starting from the flat oval, and all three seeds converged on nearly the same degraded shape.

Breaking it down term by term showed what was lost:

| | segments | drop count | highest drop | length | speed |
|---|---|---|---|---|---|
| Real Manic Miner | 89 | 6 | 10 | 481m | 16 |
| After 200 generations | 56 | 5 | 2 | 190m | 10 |

Drop count barely moved. The height of the one big drop collapsed from 10 to 2, which is what crosses the game's threshold and halves the rating.

### The cause both failures share

A track is a flat list of about 90 pieces, with nothing marking which pieces belong together. A lift hill is not a thing the code knows about; it is pieces 12 through 24 that happen to go upward. Crossover cuts two tracks at arbitrary points and joins halves, so sooner or later a cut lands inside a tall structure and breaks it. Once broken it does not grow back, because building a tall drop is hard and does not happen by accident.

That explains both failures at once. Seeding from a real ride does not help because the real ride's structure is no better protected than anything else. A bigger repair budget does not help because repairing a track that has been cut through a hill produces a whole track without the hill.

So the bottleneck is not the starting point and not the repair budget. It is that the representation has no notion of structure, and that is a representation problem rather than a parameter problem. `docs/research-plan.md` covers what to do about it.

---

## 2026-08-08 — Scoring evolution with the ported ratings did not produce better rides

`PhysicsFitness` now takes a `ported_ratings` flag so either rating model can score a run. It defaults to the old fitted weights, because switching it on did not help.

Five seeds per model, 120 generations, population 40, at a 30x30 footprint:

| Scored by | mean highest drop | mean mph | requirements cleared | mean ported excitement |
|---|---|---|---|---|
| Old fitted weights | 4.4 | 25.5 | 1.6 of 3 | 1.71 |
| Ported calculation | 4.0 | 23.0 | 1.4 of 3 | 1.67 |

The ported model came out marginally lower on every measure, including on its own scoring. At five seeds and differences this small that is noise, so the honest reading is that it made no difference rather than that it hurt.

### The hypothesis I had was wrong

I expected the requirement thresholds to flatten the search landscape: if most of the population fails every threshold, everything gets divided alike, scores bunch together, and selection has nothing to pull on. I wrote that reasoning into the class docstring before testing it, which was getting ahead of myself.

Measuring it on 120 random tracks says the opposite. Excitement under the ported model has a standard deviation of 1.55 against the fitted model's 1.03, and a 10th-to-90th percentile spread of 4.01 against 2.63. It carries more signal, not less. About 28% of random tracks already clear each individual threshold, so the population is not pinned below the cliffs either.

So I do not have a demonstrated explanation for why the more accurate model does not search better. Worth stating plainly rather than reaching for a tidy story, because the obvious candidate is now ruled out.

### What this suggests about where the real problem is

Both models produce rides averaging a highest drop around 4 against the game's threshold of 8, and the real Manic Miner sits at 10. Neither objective gets there. But an earlier 200-generation run reached a 20 unit drop, which says evolution can build that when given time. That points at the objective not being the binding constraint at this scale, and at generation count or the mutation operators mattering more than which rating model scores the result.

The port keeps its value regardless. It is the accurate predictor, which is what target ranges, finalist scoring, and the comparison against the headless oracle all need. It just is not, on this evidence, a better thing to run a search against.

---

## 2026-08-08 — Porting the real rating calculation, and what it says about our old model

`rct2/ratings.py` now holds a transcription of OpenRCT2's rating calculation rather than an approximation of it: the ride-independent sub-ratings, the Mine Train's nineteen coefficients from `MineTrainCoaster.h`, the requirement checks, and the intensity penalty. It keeps the game's integer arithmetic, including the 16.16 coefficient shifts and the int16 saturation in `RideRatingsAdd`, because rounding behaviour is part of what makes the numbers match.

### Checking it against something the port cannot influence

The useful test is to drive the port with the game's own measured stats rather than our simulation's, since a real TD6 export carries the numbers the game recorded on its own test lap. Feeding `manic_miner_test.td6`'s header through the port:

| Rating | Ported | Game stored |
|---|---|---|
| Excitement | 4.49 | 6.20 |
| Intensity | 6.18 | 6.50 |
| Nausea | 3.97 | 4.20 |

Intensity within 0.32 and nausea within 0.23 is the evidence that the transcribed constants and the fixed-point arithmetic are right. The excitement shortfall of 1.71 is not mysterious either, because I deliberately skipped three bonuses that read the surrounding park rather than the track, and all three are excitement-weighted: sheltered length, proximity at a 0.33 coefficient, and scenery at 0.26. A Mine Train running through tunnels with scenery around it is exactly the ride that would collect them. The residual landing almost entirely on the one axis where terms are missing is a better signal than a smaller error spread across all three would have been.

### What it does to the rides we actually build

On an evolved track at a 15x15 footprint, three drops, a 2 unit highest drop, 19 mph:

| | Excitement | Intensity | Nausea |
|---|---|---|---|
| Old fitted model | 4.06 | 3.65 | 2.66 |
| Ported calculation | 0.92 | 1.11 | 0.76 |
| Measured in-game, comparable ride | 0.25 | 0.28 | 0.19 |

That track fails two requirements, drop height at 2 against a threshold of 8 and speed at 8 units against 10, so it is halved twice. The old model had no way to express that and read four points high. The port is still somewhat high, which the missing park-dependent bonuses would not explain since those would push it higher still, so there is more to find. It is in the right order of magnitude, which the fitted model never was.

### A test that caught me rather than the code

My first compounding test asserted that failing one requirement halves the rating exactly, comparing a drop height of 10 against 1. It failed by one unit. The reason is that every input a requirement tests also feeds a bonus, so changing the drop height from 10 to 1 moved the drop bonus as well as tripping the threshold, and I was measuring two effects while claiming to measure one. The fix was to sit one unit either side of each threshold so the bonus difference is negligible. Worth recording because the same trap is waiting in any test of these thresholds.

### What is deliberately not in yet

Proximity, scenery, and sheltered length, for the reason above. `requirementLength` is also out: it tests the station's `SegmentLength`, which is a platform measure we do not model, and guessing at it would silently halve ratings on a rule I have not verified. Nothing consumes the port yet either. `PhysicsFitness` still uses the fitted weights, and switching it over is its own change, because it needs an evaluation of whether evolution actually produces better rides rather than just different ones.

---

## 2026-08-08 — The rating formula was never a mystery, and our model fails for a different reason than I thought

I went looking for how other people worked out RCT2's rating scales. The answer is that nobody had to work them out, because OpenRCT2 is a decompilation and the exact calculation is sitting in `src/openrct2/ride/RideRatings.cpp` with the original integer constants intact. Every ride type carries its own coefficients in its own header, so the Mine Train's nineteen modifiers and its 2.90 / 2.30 / 2.10 base ratings are all in `MineTrainCoaster.h`. There is also an [OpenRCT2 wiki page](https://github.com/OpenRCT2/OpenRCT2/wiki/Ride-rating-calculation) that writes the ride-independent formulas out in decimal, and it agrees with the source when you convert the fixed-point constants: 5242 over 65536 is the 0.08 the wiki quotes for positive vertical g's excitement contribution.

We have been fitting weights by least squares against 204 designs to approximate a function whose source code we could have read.

### The structure

Start from the ride type's base rating. For each modifier, compute a ride-independent sub-rating from one stat, multiply by that ride type's 16.16 fixed-point coefficient, shift right 16, add. Then apply requirement checks, then the intensity penalty, then per-vehicle multipliers from the ride entry, then an air time adjustment.

### Why our fitted model reads high on our own rides

I had this wrong, and the correction matters more than the original diagnosis. I said the model was extrapolating below the range of the shipped designs and drifting 2 to 4 points high. The real mechanism is that the game applies cliffs, and a linear model has no way to represent one:

```cpp
if (ride.highestDropHeight < modifier.threshold)
{
    ratings.excitement /= modifier.excitement;   // divisor is 2 for Mine Train
    ratings.intensity /= modifier.intensity;
    ratings.nausea /= modifier.nausea;
}
```

Those are divisions, not subtractions, and the Mine Train has five of them, on drop height, drop count, max speed, track length, and negative g. Each failure halves all three ratings and they compound. The ride I generated had a 3 foot highest drop against a threshold of 8 height units, roughly 20 feet, so it lost half its rating on that check alone before anything else applied. The real Manic Miner clears the same check at 25 feet.

That explains the shape of the error rather than just its size. Almost every shipped design clears these thresholds, so the fit never saw the cliff. Almost every ride we generate falls off it. No amount of refitting a linear model on the 204 designs would have found this, and the four in-game anchors I added earlier could not have either.

The intensity penalty is real too, and it works the way our removed code did: excitement loses a quarter at each of intensity 10, 11, 12, 13.2, and 14.5. Taking it out was a fair workaround while our intensity ran 3.3x high, but a correct port should bring it back.

### Prior art

Kevin Burke tried [close to this exact project](https://kevin.burke.dev/kevin/roller-coaster-tycoon-genetic-algorithms/), genetic algorithms over RCT tracks, and did the ratings work against the original x86 in IDA Pro, locating functions by hunting for strings like "Too high!". He gave up because the calculation was buried four subroutines deep. OpenRCT2 finished that job, which is the whole reason this is now a reading exercise rather than a reverse-engineering one.

### What a Python port cannot reproduce exactly

Two excitement bonuses read the surrounding park rather than the track. Proximity scores how close the track runs to scenery, ground, and itself, with a Mine Train coefficient of 0.33, and scenery scores nearby decoration at 0.26. There is also a per-vehicle multiplier on the ride entry object. Our tracks go into an empty park so scenery is near zero, but proximity would need its map walk ported to be exact.

### What this changes

Porting the real calculation is worth more than the stat-targeting fitness I proposed a few hours ago, and it makes the headless oracle a way to verify the port rather than the main source of truth. It also moves the bottleneck: with the correct formula in place, the accuracy of the stats we feed it becomes the limiting factor, and we already know our lateral g read 0.76 against the game's 1.37 on a real ride. Intensity takes lateral g at a 1:1 coefficient, so that error goes straight through.

---

## 2026-08-08 — The headless oracle works, and the flag in the game's own help is the wrong one

Ran the #6 spike. Verdict is go, and the full write-up is in [headless-oracle-spike.md](headless-oracle-spike.md). Two things are worth pulling out here.

### The documented way is the broken way

`openrct2 --help` suggests `host <park> --headless` for headless use, and it is the natural thing to reach for. It loads plugins fine. It also puts the game in network mode, where the park loads paused and `context.paused = false` throws `Game state is not mutable in this context.` The park sits frozen and `interval.tick` never fires once. Not a config problem — `pause_server_if_no_clients` was already false.

The `simulate` subcommand looked like the other obvious candidate, and it is genuinely fast: 500 ticks in 0.4 seconds, roughly 30x realtime. But a probe plugin under it printed nothing at all, and the source says why — `SimulateCommands.cpp` calls `gameStateUpdateLogic()` in a bare loop and never starts the scripting engine. It advances a park quickly and can tell you nothing about the result.

What works is the invocation with no subcommand at all: `openrct2 <park> --headless`. Plugins load, and a plugin can unpause itself. I would not have found that by reading the help text, only by testing all three and watching which one ticked.

### The cost is what decides the architecture

Speed 4 ("hyper") runs 318 ticks/sec against 40.7 at normal — 8x. Speed 8 is rejected outright rather than clamped, so 8x is the ceiling. Startup to plugin-running is 0.15s and amortizes across a batch, since one process can evaluate many candidates.

That puts a test lap on a ~30 in-game-second ride at about 4 seconds wall clock. A 50x100 run is 5,000 evaluations, so scoring every individual is 5.5 hours; scoring the top 10 of a run is 40 seconds. The roadmap already called for a hybrid of proxy-for-all and oracle-for-elites, and I had been treating that as a sensible design preference. It isn't — it's the only thing the measured number supports.

### Two traps for whoever implements this

Ratings come back x100 from the plugin API (652 is 6.52) and x10 from TD6 headers, where our own `RATING_PER_UNIT` is 0.1. Comparing the two without converting yields a clean 10x error that would read as a modeling failure rather than a units bug — the same shape as the `max_lateral_g` raw-byte mistake during #23, which is why it is called out in the doc.

And an unrated ride reports excitement `-1`, not 0. Feeding that into fitness unconverted would score an untested track as merely slightly bad rather than unmeasured.
## 2026-08-08 — First in-game reading of a CoasterRequest-targeted ride

Ran the new `CoasterRequest` path end to end and loaded the result in the actual game, not just through the simulator:

```
python evolve_coaster.py --fitness physics --max-width 15 --max-depth 15 \
  --target-excitement 5:7 --target-intensity 0:8 --target-nausea 0:5 \
  --generations 150 --population 60 --rng-seed 42 --output my_ride.td6
```

The physics-level stats held up well:

| Stat | Predicted | Game |
|---|---|---|
| Max speed | 17.5 mph | 18 mph |
| Drops | 2 | 2 |
| Airtime | 0.0s | 0.00s |
| Lateral g | 0.76 | 1.37g |

Drop count matching exactly is the #33 fix showing up in a real ride, not just a fixture test. Lateral g is off by more than the ~0.5g residual documented for #23's fit set, but that fit was tuned on 6 real designs, not a track this short and slow, so it's outside the range that fit was ever checked against.

The ratings were not close:

| Rating | Predicted | Game |
|---|---|---|
| Excitement | 3.91 | 0.25 |
| Intensity | 3.49 | 0.28 |
| Nausea | 2.77 | 0.19 |

This is not a new failure. It is the exact gap `RATING_WEIGHTS` already documents: the 204-design calibration set bottoms out at 0.3 excitement, this ride scored 0.25, and below the fitted range the model reads roughly 2-4 points high. It does here too, on all three ratings, within about half a point of that stated bound.

One reading is not enough to refit anything — the same section notes four prior in-game anchors barely moved a 204-row fit — but it is a second confirmation, on a target-range-driven ride rather than an open-ended one, that the actual gap is in `rate()`'s extrapolation below the shipped range, not in `simulate()`'s physics. That is the case #6 (headless OpenRCT2 as oracle) exists to close: enough of these readings to matter, gathered automatically instead of one manual load at a time.

---

## 2026-08-06 — A request is an object now, not scattered CLI flags

Issue #5 asked for a `CoasterRequest`: footprint, excitement/intensity/nausea ranges, cost range, all optional. Most of the scoring behind it already existed — `RatingTargets` and `PhysicsFitness`'s distance-from-window scoring landed earlier without anyone calling it that. What was missing was the object itself: one thing a caller builds that carries "what ride do I want" from the CLI into fitness, instead of five separate arguments that happened to line up.

`CoasterRequest` lives in `rct2/fitness.py` next to `RatingTargets`, and `PhysicsFitness.from_request()` builds a fitness function from one. `evolve_coaster.py` now constructs a `CoasterRequest` from its parsed args and hands it to `from_request` rather than assembling `RatingTargets` inline — the CLI is a caller of the same API a script would use, not a special case.

### The one field that doesn't do anything

`cost` is on the dataclass because the roadmap's vision names a cost range as part of the request. It is not scored. There is no per-piece price data anywhere in this codebase to score it against, and estimating one wasn't in scope here. `PhysicsFitness.from_request` silently ignores it rather than raising, which is worth being honest about: a caller who sets `request.cost` and expects it to shape evolution will not get that. Documented on the dataclass itself so it's visible at the point someone would reach for the field, not just here.

### What actually needed proving

The acceptance criteria wanted more than the dataclass compiling — "an evolution run constrained to a footprint produces a track that fits it" is a claim about selection pressure, not construction. `ProxyFitness` already penalizes out-of-bounds tracks per excess tile, but nothing before this checked that penalty was strong enough, over real generations of mutation and crossover, to actually hold a population inside a tight footprint rather than just discourage wandering past it. Ran it — 12x12 against a seed that starts well inside that box — across five RNG seeds before trusting it as a regression test, since one seed passing proves less than it feels like it does.

---

## 2026-08-06 — The drop counter wasn't wrong about height, it was wrong about what a drop is

Issue #23's g-force fix closed, but its sibling stayed open: on `generide-v6`, the game counts 2 drops and we counted 1, even though the drop height and speed we computed were both close to the game's numbers. That split — geometry right, count wrong — was the tell that this wasn't a threshold-tuning problem.

### Tracing the actual profile

The track's elevation, one point per segment: a climb from 0 to 10, then an unbroken-looking descent from 10 back to 0 with a flat stretch at 8 partway down. `count_drops` walked that as one continuous descent run and counted it once past `DROP_THRESHOLD_UNITS` (3 height units). Geometrically it is one drop. The game says two, which meant our definition of "drop" was wrong, not our arithmetic.

### What the game actually counts

Read `Vehicle.cpp` rather than guess from more samples, same as #23 and #32 before it. The real rule has no height minimum at all:

```cpp
else if (ted.flags.has(TrackElementFlag::down) && velocity >= 0)
{
    ...
    if (curRide->numDrops < Limits::kRideMaxDropsCount)
        curRide->numDrops++;
    ...
}
```

`numDrops` increments the instant the train enters a run of downward-sloped track elements — not when the run ends, and not gated on how tall it turns out to be. The run persists across consecutive downward elements and ends the moment a non-downward element interrupts it (`!ted.flags.has(TrackElementFlag::down)`). A flat plateau in the middle of a hill isn't a continuation of the same drop, it's a boundary between two.

Our own `DROP_THRESHOLD_UNITS = 3` was filtering out short runs entirely — on `generide-v6`, the first 2-unit descent before the plateau never cleared it, got silently reset to zero, and vanished from the count. The remaining 8-unit descent to the bottom was the only thing left to count, hence 1 instead of 2.

### The fix

`count_drops`'s logic in `simulate()` now increments on the transition into a downward run rather than accumulating height and checking it against a minimum at the end. No threshold, because the game has none. `highest_drop` and `total_drop_height` still accumulate per-run height for the rating features that use them — that part of the geometry was already correct, so it stayed.

### Confidence, and its limit

`generide-v6.td6` isn't a committed fixture (same situation as #23's fit designs), so the regression test reproduces the shape of the bug instead: a climb, a short descent below the old threshold, a flat plateau, then a longer descent, asserting 2 drops. That's real evidence the *rule* is now right, not evidence pinned against the exact game export. The next design that surfaces a drop-counting disagreement is worth turning into a committed fixture the way `manic_miner_test.td6` was for #23.

---

## 2026-08-02 — The g-force model was solving the wrong physics problem

Fixing the g-force overestimate turned out not to be a calibration problem. It was a modeling problem: we were computing real centripetal physics for a game that does not use real centripetal physics.

### What the old model did

Vertical g through a slope transition was `v²/(radius·g)`, with the radius derived from a single track piece's own tile length and its angle change. Standard mechanics. On a real ride it read two to four times too high, and not by a consistent ratio, which ruled out a simple scale-factor fix. The two designs closest to flat were nearly exact; the ones with real hills were the worst offenders.

### What the game actually does

I pulled OpenRCT2's real `Vehicle::GetGForces()` from source instead of continuing to guess at the shape of the error. It is:

```cpp
gForceVert += abs(velocity) * 98 / vertFactor;
```

Velocity to the first power, not the second. `vertFactor` is a lookup value that varies continuously through each track piece, baked into the game's original 1999 data per piece type. There is no radius anywhere in it.

So the old model wasn't a bad estimate of the right thing. It was a correct implementation of the wrong thing. RCT2's ride physics were built from measurement and hand-tuning, not from a coaster textbook, and no amount of scaling a `v²` term was ever going to fit a `v¹` game.

### The fix, and what it needed

We don't have the real `vertFactor` tables. Extracting them would mean pulling per-piece, per-progress values for dozens of track types, well past the scope of this fix. So the fix keeps our own geometric shape factor (angle change over arc length, doing the job `vertFactor` does in the real game) but corrects the exponent: linear in speed, with a constant fitted against real designs standing in for the game's own per-piece constant.

Fitting needs real segment lists, which narrows the calibration set hard: only 7 of the 204 shipped designs use exclusively pieces our segment table knows, and one of those seven had to come back out. Doubledrop's real export carries zero chain-lift indices, our simulation nearly stalls it climbing out of the station as a result, and a corrupted speed trace would have quietly bent the fit to explain an unrelated bug. Six designs and eighteen numbers (three g-axes each) is what the fit actually rests on.

I found the exclusion by generalization-checking rather than assuming it was safe. Before trusting the fitted constant, I ran it against `manic_miner_test.td6`, the one design that's actually committed to this repo and was not part of the fit at all. It landed within the same error band as the six it was tuned on, which is the evidence that mattered: a coefficient that only reproduces its own training data proves nothing.

### The bug the check caught

Partway through, the fixture check disagreed badly with the fit on lateral g — predicted three times the real value on a ride the coefficient should have handled well. Tracing it down, my fitting script read `Ride.max_lateral_g`, which is the *raw stored byte*, not `max_lateral_g_force`, the converted value. I had fit a coefficient against integers like 4 and 5 as though they were already g-forces. Checking against a second, independent source of truth is what surfaced it. Fitting against the seven designs alone would have looked internally consistent and been wrong in exactly the silent way a bad scale factor always is.

### Where it landed

Against the six real designs in the fit: positive vertical g within about 0.2g (was 2-4x high), lateral g within about 0.5g (was 3-4x high). Negative vertical g improved from being 2-6x too deep to about 0.3-0.4g too shallow, better, but the one axis still visibly off, and left that way rather than chased further on a six-design sample.

Checked against our own rides, which were no part of any fit: v6's positive g went from 2.94g predicted (37% high) to 1.92g (11% low) against a real 2.15g.

### What's still not fixed

Negative g's remaining gap, and the segment-vocabulary limit that held this fit to six designs. More of our own rides measured in-game is what would let this get tighter, same as every other calibration effort this week — the game doesn't ship rides in the range ours occupy, and it doesn't ship us a wider variety of track pieces than 46 of them either, at least not ones we can read yet.

---

## 2026-08-02 — Fitting the rating model, and finding out where the data runs out

The rating weights are now fitted against 204 real track designs instead of being nine numbers somebody typed once. The headline number: ranking correlation against the game's real ratings went from 0.45 to 0.87 for excitement. But the more useful finding is where the fit stops working, and why.

### What was actually broken

Two things, and only one of them was the weights.

The base constant was 2.9. Every ride started there before a single measurement was added, and plenty of real rides never reach 2.9 in total. So the formula could not express "this ride is bad."

The bigger problem was structural. The old `rate()` subtracted from excitement whenever intensity passed a cap of 10. Our intensity readings were wildly inflated, so on the real Manic Miner it returned 21.7 against the game's 6.5, the cap fired, and a genuinely good coaster came out at 0.10 excitement. Every hill and every bit of speed pushed intensity up, tripped the cap, and cost excitement. That is the mechanism that taught evolution to build flat, short, cautious tracks. It was not a tuning problem, it was a sign error in what the objective rewarded.

### Splitting prediction from preference

The fix that mattered most was not a number. `rate()` now predicts what the game would say and nothing else, with the three ratings computed independently the way the game computes them. Wanting to avoid punishing rides is a preference about which tracks we like, so it moved into `PhysicsFitness` where the other preferences live.

That separation is the same shape as the buildable-versus-runnable split from last week. Mixing "what is true" with "what I want" inside one function meant a bad estimate of the first silently corrupted the second, and there was no way to notice because both lived behind the same call.

### The fit

Least squares against `data/calibration.csv`, in the game's own units so each coefficient stays interpretable as points per mph rather than a compound of two conversions.

Inside the range the designs cover, it is decent: r-squared 0.73 for excitement, 0.85 intensity, 0.61 nausea. Given the game's own measured stats for Manic Miner it predicts 6.00 against an actual 6.10.

Ranking, which is what evolution actually consumes, improved more than absolute accuracy did:

| | fitted | old |
|---|---|---|
| excitement | 0.87 | 0.45 |
| intensity | 0.84 | 0.74 |
| nausea | 0.58 | 0.49 |

### Where the data runs out

This is the part worth remembering. Every ride generide has produced scores below 200 of the 204 shipped designs. Only one shipped design scores below 1.02. None score below 0.25.

So when the model is asked about our own output it is extrapolating past the edge of everything it learned from, and it reads two to four points high. I tried three model forms to fix that, including fitting through the origin and fitting in log space, and none of them extrapolated. Then I added our four in-game measured rides as training anchors and validated leave-one-out. That did not fix it either, which in hindsight is obvious arithmetic: four rows against 204 barely move a fit.

The honest conclusion is that the shipped designs cannot teach the model about bad rides, because the game does not ship bad rides. The only source of data in that region is our own tracks, measured in the game. Each one Josh tests is worth more than any modelling cleverness, because it covers territory nothing else does.

### What this does and does not fix

It does not make our predictions accurate. Feeding our simulated stats into the new weights still overestimates, because our g-forces read high, which is the same issue as #23 and is now cleanly separated from this one. The proof that the weights themselves are fine is that swapping in the game's own stats for the same ride lands within 0.1.

What it does fix is the direction of the objective. Evolution is no longer punished for speed and drops. On the same seed and settings that previously produced a 32-segment track topping out at 11.9 m/s, it now produces 78 segments at 18.9 m/s with more than double the drop height.

Whether that is actually a better ride is a question only the game can answer, which is the whole lesson of the last three days.

---

## 2026-08-02 — What the AI was good at, and what it couldn't do at all

This entry isn't about the coaster. It's about how I've been working, because the last two days made the division of labour clearer than anything else on this project has.

The short version is that the agent generated an enormous amount of verification and almost none of it found anything, while the three things that actually mattered all came from outside the code.

### The verification that didn't help

Over two days the agent ran the fitness function across 403 generated tracks to prove a refactor was score-identical, round-tripped all 204 track designs the game ships, built an 82-track corpus to check the stall screen against the physics model, and ran A/B tests across dozens of seeds. All of that was fast, careful, and correct. Almost none of it found a real problem.

It couldn't have. Every one of those checks was our code being compared against our code. The genetic algorithm was passing construction validation on 100% of runs while producing rides no train could finish. The fitness function was ranking coasters in exactly the reverse order the game does. The whole test suite was green the entire time, because the tests and the thing being tested shared the same wrong assumptions.

That's the part I want to remember. An agent can produce internal consistency in unlimited quantity, and internal consistency tells you nothing about whether your model matches reality.

### What did help

Three things moved the project, and all three were contact with something outside our own code.

I built a generated ride in OpenRCT2 and read the ratings window. That's what showed our excitement numbers were about 25 times too high and, worse, ranking rides backwards. It took two minutes.

I looked at the station and said the platform was too short. That turned out to be a track piece we had defined and never once emitted, and chasing it flushed out two more bugs that had been sitting there for weeks.

The agent read OpenRCT2's source instead of inferring the file format from samples. That fixed two byte offsets and a scale factor it had gotten wrong the day before while sounding certain.

### On how sure it sounds

The agent's confidence is least reliable exactly when it feels strongest, and the failure has a consistent shape: it does some inference, gets a tidy answer, and the tidiness reads as knowledge.

The clearest example was the g-force scale. It told me the value was "confirmed three independent ways." What it had actually done was compare the g-force the game displayed for *our* ride against the byte stored in *Manic Miner's* file. Two different rides. The numbers happened to land close together and it stopped looking.

So I've stopped reading confidence as a signal. What I read instead is whether it showed me a number that came from outside the code it was writing. A source citation, a screenshot from the game, a second derivation that doesn't share a code path with the first. When it says "verified" and the verification is its own code agreeing with its own code, that's not evidence.

The agent itself put the useful version of this well, when it graded its own checks by strength: two unrelated derivations landing on the same integer is strong, a physical floor that the wrong answer violates is strong, and a tight cluster of ratios is weaker than it looks because a wrong answer clusters too.

### Where it was genuinely good

Once I handed it a real data point, it was fast. From one screenshot it found the inversion, traced it back to the g-force model as the root cause, remembered the template file had stored ratings in it, found 204 more of them on my disk, and read the format spec to decode them. That's a lot of ground in one sitting, and it's exactly the kind of work where breadth and speed pay.

It was also good at things that are tedious enough that I'd have skipped them. Running the round trip against 204 files instead of the one fixture, which is how the element flag data loss surfaced. Tracing a station-handling assumption through three separate call sites. Re-deriving every number in a pull request description instead of taking them on trust.

So the split isn't the one I expected, where the machine does the boring parts and I do the clever ones. It's that the agent is quick inside a set of assumptions and structurally can't check the assumptions. Putting the thing in front of reality is the part I can't delegate.

### What I'd change

Front-load the reality check. Everything the agent built before I put a ride in the game was optimizing against a broken objective, and no amount of its testing would have caught that, because the objective and the tests agreed with each other. On this project that means a generated ride running in OpenRCT2 should gate further fitness work, not follow it.

The other thing worth naming is the category of decision where there's no fact to look up. Station length of 6 tiles was a judgment call and there's no derivation that produces it. Same with where the file belongs on disk, and with telling it that its explanations were hard to follow. It didn't push back on any of those, which was right. When there's no correct answer to find, it shouldn't be the one deciding.

---

## 2026-08-02 — Reading the format instead of guessing at it

The job was to decode the ride statistics stored in the TD6 header: speed, ride length, g-forces, drops, drop height, air time. The game writes all of that in when it saves a design, and we had been ignoring it.

The result matters less than the method, because I had already tried this the day before by inference and gotten two things wrong.

### What guessing produced

Yesterday I worked out the header layout by dumping six sample files and looking for byte patterns that moved sensibly. It felt convincing at the time. I found what looked like vertical g-force at 0x55 and 0x56, checked the values against two in-game screenshots, and told myself it was confirmed three ways.

Two of those conclusions were wrong.

Air time is at 0x4A, not in the 0x53 to 0x5A block where I had assumed the stats lived. And 0x57, which I had left as an unknown, is lateral g-force.

The g-force scale was wrong too, and the way it was wrong is worth writing down. I had compared the g-force the game displayed for *our* generated ride against the byte stored in *Manic Miner's* file. Different rides. The numbers happened to line up, so I called it confirmation. It was a coincidence dressed as evidence.

### What reading the source produced

OpenRCT2 defines the file layout as a C++ struct, `TD6Track` in `src/openrct2/rct2/RCT2.h`. Every field carries its offset as a comment and the struct ends with `static_assert(sizeof(TD6Track) == 0xA3)`, which is the same 163-byte header we have been round-tripping since Phase 1. Ten minutes of reading settled every offset, including the two I had wrong.

The scale factors were the other half. A stored byte of 62 means nothing until you know whether to divide by 10 or by 100. Those live in the T6 exporter and in `RCT12.h` as named constants: `kTD46RatingsMultiplier` is 10, `kTD46GForcesMultiplier` is 32, and the drop count is masked to its low six bits with `kRCT12RideNumDropsMask`.

### How to check a conversion when you have no ground truth

This is the part I want to remember, because it generalizes. A wrong scale factor produces numbers that look perfectly reasonable. There is no error, no exception, nothing to notice. So the question is how you check one without being able to see the right answer.

Three things worked, and they are not equally strong.

**Agreement between two unrelated derivations.** The shipped Manic Miner stores 70 in its drops byte. Masked the way the source says, that becomes 6. Our own physics model, which has never heard of the TD6 header, counts 6 drops walking that same track. Two routes to the same exact integer is the strongest check available, and it is the reason I believe the mask.

**A physical floor the wrong answer violates.** Under the correct scale, the gentlest shipped rides report 0.96g as their maximum vertical g. That is the 1g of sitting still, which is exactly what a flat ride should report. Under the scale I had guessed, the same rides report 0.75g, and no ride can have a *maximum* below the force you feel not moving. The wrong answer is not merely unlikely, it is impossible, which is what makes this check decisive.

**Ratio clustering, which is weaker than it looks.** Across five shipped designs we can simulate, our predicted top speed divided by the stored value times 2.25 mph lands between 1.05 and 1.10 every time. I was initially pleased with this. Then I noticed a wrong scale factor would also produce a tight cluster, just centred somewhere else. The clustering only tells me the relationship is linear and there are no outliers. What supports the scale is that the centre is near 1 rather than near 4. That is real evidence but it is softer than the other two, and the spec now says so.

The distinction matters for the calibration work coming next. When I start fitting rating weights against a few hundred real designs, "the numbers look plausible" is going to be the failure mode again.

### The one I did not finish

Air time has a conversion in the exporter, `(runtime * 123 + 512) / 1024`, but that converts into a runtime unit I could not pin down, so I do not know how many seconds a stored value represents. The community documentation says multiply by four, which would give our test ride 40 seconds of airtime on a Mine Train. Not believable.

So the field ships as a raw byte with no seconds conversion and a note explaining why. Shipping a number I could not defend would have been worse than shipping nothing, especially since the whole point of this exercise was to stop guessing.

### A bug that fell out of widening the test

Our round-trip test has always run against one fixture. Since I was touching the header, I ran it across all 204 designs the game ships instead. Only 139 came back byte-identical.

Every difference is in track element flag bytes, and every one is in bits 3, 4, or 5. Our element decoder reads four things out of that byte and ignores those three bits, so the encoder writes them back as zeros. We have been quietly losing data on any design that uses them.

I checked it was not mine by stashing the change and rerunning: 139 out of 204 before, 139 out of 204 after. Filed as issue #27 rather than folding it in.

The fixture round-trips cleanly, which is why this survived since Phase 1. A single test file told us the round trip worked, and it did work, for that file.

### The pattern, for the third time

Yesterday I told Josh the biggest lever on this project was not the model or the tooling, it was that I keep guessing at things I could read. Then this issue demonstrated it in the first ten minutes.

That is now three times. The header-gap trap in Phase 1, where the answer was in the file I already had. The completability split last week, where `create_simple_circuit` was sitting there as a counterexample the whole time. And now a format definition that is open source and searchable.

The failure is not laziness. Each time, inference produced an answer that looked right, and looking right is enough to stop looking. The rule I want is narrower than "read the source", because I do read things. It is: when the cost of being quietly wrong is high and an authoritative definition exists, go get it before writing code on top of a guess.

---

## 2026-08-01 — I put a ride in the game, and found out the fitness function was pointed backwards

I built a generated coaster in OpenRCT2 and read what the game thought of it. That is the first ground truth this project has ever had. It went badly, then worse, and then it turned into the clearest path forward I have had in months.

### The first real numbers

`generide-physics-7`, in the game:

| | our model | the game |
|---|---|---|
| Excitement | 5.88 | 0.24 |
| Intensity | 9.53 | 0.28 |
| Nausea | 6.78 | 0.19 |

About 25 times out.

The physics underneath held up much better. We predicted 11.6 m/s top speed against the game's 21 mph, which is 9.4, so roughly 23 percent high. Drop count and drop height were close. What was broken was the table that converts measured stats into ratings, which nothing had ever checked.

And the game was right. 616 feet of track, a 9 foot drop, no airtime. Excitement of 0.24 is an honest score for that.

### The station was never a platform

Two things looked wrong to me in the game. The boarding platform was only two tiles long, and there was a bare empty square beside it.

Both had the same cause. `MIDDLE_STATION` (0x03) has been defined in the segment data since the beginning and no code ever emitted it. Our station was `BEGIN` immediately followed by `END`, which is the shortest thing the format expresses and is degenerate: the game reserves station footprint with no middle piece to render on. The real Mine Train export uses `BEGIN, MIDDLE, MIDDLE, END`.

Default platform is now 6 tiles and settable with `--station-length`. Three separate places assumed exactly two pieces and would have chewed the middles back out. The one I would never have found by reading was in `evolution.py`: it checked whether element 1 was `END_STATION` and spliced one in when it was not, so on a track starting `BEGIN, MIDDLE` it inserted an END where a middle belonged. I only caught it because I regenerated a ride after fixing the other two and it still came out with a two tile station.

### Two bugs the longer station flushed out

Neither was caused by the station work. Lengthening the platform just made them visible.

**The physics fitness scored open circuits better than real ones.** `simulate()` walks the segment list once and reports `completed` when the train reaches the end without stalling. A short open stub does exactly that, because the station drives it the whole way. The only cost was one generic issue at `validity_weight`. So a station plus four flats scored -15.7 and a genuine closed circuit scored -53.2, and evolution converged on stubs.

A longer station made it worse by giving stubs more powered track, which is how it surfaced: physics-evolved tracks dropped to 2 of 5 construction-valid at mean length 20. `ProxyFitness` was unaffected the whole time, because its open circuit penalty is a flat 10000 rather than a graded weight. Giving `PhysicsFitness` the same took it back to 5 of 5 at mean length 37.6.

**The entrance and exit could be walled inside the track.** Placement was pinned one tile east of the platform no matter which way the loop ran, so any track curving east enclosed both structures and no guest could reach the ride. The seed circuit turns right, so it has been sealing in its own entrance since the day it was written. Placement now tries both sides and takes one that flood fills to open ground.

### The model was not just wrong, it was backwards

A second ride gave a second data point: the game said 1.02 excitement where we said 5.36.

Then I remembered something I should have checked in Phase 1. TD6 headers store the ratings the game assigned, and `data/sample_rides/manic_miner_test.td6` is a real export. The answer had been sitting in the repository the entire time.

| Ride | game excitement | ours |
|---|---|---|
| Manic Miner, real and hand built | 6.10 | 0.10 |
| generide-v3 | 1.02 | 5.36 |
| generide-physics-7 | 0.24 | 5.88 |

The game ranks those three in exactly the reverse order we do.

The mechanism is a chain. Our intensity reads about 3.3 times high, so on the real Mine Train it returns 21.7 against the game's 6.5. That blows past our `intensity_cap` of 10. The cap exists to slash excitement for punishing rides, so it fires, and a genuinely good coaster comes out at 0.10. Meanwhile a flat boring loop stays under the cap and scores 5.36.

So `PhysicsFitness` has been actively selecting against good coasters. Every drop and every bit of speed pushed intensity toward a threshold that destroyed the score, and over 150 generations the algorithm learned the lesson we accidentally taught it. The rides are not boring because the search got unlucky. They are boring because the objective was inverted and the search did its job well.

Worth recording that I got this wrong twice before getting it right. I first called the uncalibrated ratings a scaling problem, then a throttling problem. They were an inversion, which is a different and much worse thing.

### There are 204 answers sitting on the disk

The game ships 204 track designs inside the RCT Classic app bundle, and every one stores the ratings the game gave it.

We can simulate 7 of them. Our segment table knows 46 pieces; those designs use 193 we have never defined. I measured the payoff curve, and adding the 60 most common missing pieces still only reaches 49 of 204. It is a long tail.

### The header carries the stats too

The file stores more than the ratings. It stores what the game measured, which is the same set of numbers the in-game ratings window displays.

Bytes `0x55` and `0x56`, divided by 4, are the maximum positive and negative vertical g. Three independent checks agree: Manic Miner stores 8, giving 2.00g; the two in-game screenshots of our own rides showed 1.96g and 1.87g, which would store as 7 or 8; and across all 204 designs the values stay in a plausible range with the negative field always small and negative.

That matters twice over. It means the calibration data does not depend on simulating anything, so the segment vocabulary stops being a blocker. And it immediately explains the inversion:

| Design | game max +g | ours |
|---|---|---|
| Manic Miner | 2.00 | 5.01 |
| Penguin Paradise | 2.00 | 7.50 |
| Penguin Toboggan | 2.00 | 7.88 |
| Creaky Dips | 1.75 | 4.48 |

Our g-force model reads two to four times high. Inflated g produces inflated intensity, inflated intensity trips the cap, the cap destroys excitement. One bad number at the bottom of the stack inverted the whole objective.

### What changes

The roadmap said calibration waits on running OpenRCT2 headless. It does not. A few hundred real designs with real ratings and real measured stats are already on disk, and reading them is a parsing problem rather than an automation problem. Headless OpenRCT2 is still the right long term oracle for scoring new candidates, but it is no longer what stands between us and weights that mean something.

The immediate work, in order: finish decoding the header stat fields against the OpenRCT2 source rather than inferring offsets from six samples, fix the g-force model against real values, then fit the rating weights on the full set.

One lesson I keep paying for. This is the third time in this project that the answer was already inside an artifact I had, and I went looking for a way to generate the answer instead. The header gap trap in Phase 1, the completability split last week, and now a calibration dataset that shipped with the game. Read the file first.

---

## 2026-08-01 — Buildable is not runnable, and a fitness function that was lying

Two fitness bugs landed today. The first one had been quietly poisoning every evolution run. The second had never hurt anything, because nobody had used the broken code yet.

**The train that never finished.** Evolving with the default proxy fitness, population 30, 50 generations, produced tracks that passed construction validation every single time and completed their simulated circuit one time in ten. Ten seeds, one runnable coaster. The GA had been optimizing for something that looked like a coaster and could not be ridden.

The cause was a gap between two energy checks. `_energy_issues` flagged segments that climbed higher than the lift could carry the train, and nothing else. A train that ran out of speed on flat ground from accumulated friction was invisible to it, so `validate_construction` and `physics.simulate` disagreed about whether a ride could be completed, and fitness believed the wrong one.

**Why the obvious fix was wrong.** `_energy_issues` clamps its available-energy budget at zero, and that clamp looks exactly like the bug. Remove it and the flat-ground stall gets caught. It also fires on any flat track sitting at the datum, which flags `create_simple_circuit()`.

That seed is a flat, liftless eight-segment loop. OpenRCT2 builds it without complaint and no train can run it; the simulation stalls it at segment 5. It is also the GA seed and the fixture underneath most of the test suite. Folding a stall check into `.valid` would have made the project's own starting point illegal.

So the split I should have drawn months ago: `.valid` means the game would accept this track, and nothing more. Completability is a separate question owned by `physics.py`. For callers that have to stay physics-free, `construction.energy_stall_index()` carries the same energy accounting in height units as a cheap screen. It walks the train's kinetic energy as head with no floor, so friction death on the flat counts the same as failing to crest a hill.

**Calibration, and the thin margin I want on record.** Against the simulation over a corpus of evolved, random, and fixture tracks, the screen agreed 69 times out of 72, up from 51. More importantly it never passed a track that actually stalls. I re-ran that on a fresh 82-track corpus with different seeds and got the same shape: 76 agreements, zero unsafe passes, six tracks rejected that would have completed. Erring conservative is the right direction for a screen.

The part I do not love is how little room it has on real content. The real Mine Train clears the screen by 0.061 height units, which is about half a segment of coasting. The screen charges flat per-segment friction where the simulation charges per meter of arc length, so it overcharges straights and undercharges wide turns. A legitimate ride with a longer run-in to its lift hill could get falsely flagged. The clean fix is to share one arc-length model through `segments.py`. Writing it down here so I do not rediscover it by surprise.

Wired in as a graded penalty, the same shape the physics fitness already used for stalls, completion went from 1 of 10 to 10 of 10. Tracks also got shorter, 50.8 segments down to 28.8, because the proxy now trades length for runnability. That is a real change in what the fitness wants, and it means the proxy-versus-physics comparison I ran last week was measuring a fitness function that no longer exists.

**So I re-ran it, and the headline flipped.** Same ten trials, same settings:

| Metric | Proxy (before) | Proxy (now) | Physics |
|---|---|---|---|
| Completes circuit | 10% | 100% | 100% |
| Max speed (m/s) | 2.6 | 7.2 | 8.6 |
| Drops | 0.0 | 0.3 | 0.8 |
| Elevation changes | 4.4 | 7.3 | 11.2 |

The finding I called damning last week, that physics-evolved tracks beat proxy-evolved tracks on the proxy's own metric, is gone. Each fitness now wins on its own scale: proxy-evolved tracks score 123.5 under the proxy against 91.8 for physics-evolved ones, and physics-evolved tracks score 50.6 under physics against 45.7. That is what two genuinely different objectives should look like, and it is what the benchmark was built to detect.

The physics fitness still finds livelier rides, roughly twice the drops and half again the elevation changes. The difference is that it is no longer beating the proxy by exploiting a bug in it. It is winning on the axis it actually optimizes, which is a much less interesting result and a much healthier one.

Chasing this also turned up a small piece of waste. `ProxyFitness.evaluate` was resolving the chain lift set three separate times per call, once inside `validate_construction` and twice more afterward, when the first call already returns it. Fitness runs on every individual in every generation, so that class of thing compounds. Fixed by passing the resolved set through, verified behavior-neutral over 300 tracks.

**The second bug: a class that promised something it did not do.** `WeightedProxyFitness` is documented as proxy fitness with configurable weights for experimentation. It scored geometry only. No construction validation, no collisions, no slope or bank violations, no energy, no stalling. Tuning weights on it would have produced tracks the game rejects, and the results would not have transferred to the fitness the GA actually runs.

Nothing in the repo referenced it, which is exactly why it rotted. It was written as a convenience for experiments I never got around to running, and then `ProxyFitness` grew six penalties it never got.

The tempting fix was to copy the missing penalties across. That would have left two implementations of the same rules and guaranteed a repeat. Instead `WeightedProxyFitness` now holds the whole scoring implementation with every reward and penalty as a weight, and `ProxyFitness` is that class with the tuned defaults. One copy of the rules, nothing left to drift.

Before committing I checked the refactor against the old `evaluate()` body copied verbatim, over 403 valid and invalid tracks. Zero score differences. The test that matters most pins the two classes together so a term added to one and not the other fails the build, and I confirmed it is not vacuous by simulating that drift and watching it catch.

**Two things the tests taught me.** Writing a test that every weight actually reaches the score sounds like paperwork. It found two real things. Random track generation goes through the validator now, so it produces legal tracks and never exercises the slope or bank branches at all; those tests need hand-built broken tracks. And `missing_lift_penalty` can never fire. Scoring calls `estimate_energy_violations` with no lift set, so it falls back to `default_lift_indices`, which returns exactly the first hill's own indices, and then asks whether any of those indices is in that same set. Always true. It is dead code that has been sitting there looking like a safety net.

I left the behavior alone and wrote a test documenting it rather than pretending the branch was covered. It becomes reachable only if scoring starts accepting real per-segment lift flags.

**The lesson I keep relearning.** Both bugs are the same shape as the header-gap trap from Phase 1 and the `cosdeg` bug before it. Something is structurally correct and quietly incomplete, and the incompleteness is invisible until you check it against an independent source of truth. The round trip caught the first. The physics simulation caught this one. A fitness function with no second opinion will happily tell you it is doing great.

---

## 2026-07-26 — The benchmark that found a bug instead of an answer

`PhysicsFitness` worked, but nothing established whether it changed the search in a way that mattered. Maybe the physics model finds tracks the proxy would never reach. Maybe it finds the same tracks by a slower route. So I built `benchmark_fitness.py` to measure it.

**The design problem.** The two fitness functions score on incompatible scales, so comparing their raw numbers says nothing. What I wanted was cross-scoring: evolve a winner with each, then score every winner under both. If proxy-evolved tracks already score near the top under the physics fitness, the two are searching for the same thing. If they diverge, each is finding tracks the other misses. Both approaches get matched seeds so they start from the same random sequence and differ only in what they optimize.

**What it found was not what I was looking for.** Ten trials at 50 generations, population 30:

| Metric | Proxy | Physics |
|---|---|---|
| Completes circuit | 10% | 100% |
| Max speed (m/s) | 2.6 | 8.6 |
| Drops | 0.0 | 0.8 |
| Elevation changes | 4.4 | 11.2 |

Proxy-evolved tracks did not complete their circuit. One in ten. They passed `validate_construction` every time. The seed-42 winner was 56 segments spanning two height units, roughly a metre and a half of total elevation, stalling at segment 6 before the train ever reached its chain lift at segment 16. A flat oval with a bump in it. Max speed of 2.6 m/s is barely above the 2.2 m/s the lift pushes it out of the station at, and it never dropped at all.

I set out to compare two search strategies and instead found that the default one had been optimizing for unrideable track this whole time.

**Why the proxy settled there.** The penalty structure. An elevation change earns 5 points. An energy violation costs 50, and a missing first-hill chain lift costs 200. Hills are worth very little and risk a lot, so evolution found the safe local optimum: long, flat, twisty, and technically valid. The physics fitness rewards speed and drops directly, so it pushes into hills and collects the proxy's elevation points as a side effect.

That produced the result I found most damning at the time. Physics-evolved tracks beat proxy-evolved tracks **on the proxy's own metric**, 160.6 to 146.3. The proxy was losing at its own game because the thing it was avoiding was not actually the thing that makes a track bad.

**What I did not do.** I did not change either fitness function in this PR. It is a measurement script, and I wanted the measurement on record before touching the thing being measured. The obvious follow-up went in the notes: close the gap where `_energy_issues` calls a stalling track valid because it only checks climbs against the potential-energy budget and never a train that runs out of momentum on the flat.

Worth being honest about the limits of this. Everything here is measured by my own physics model, so it establishes that the proxy and the physics model disagree. It does not establish that the physics model is right. Building one of these flat proxy tracks in OpenRCT2 and watching whether the train actually stalls is what would confirm it, and that is still on the list.

---

## 2026-07-19 — A physics simulation replaces the geometric guesswork

The fitness function now simulates the ride instead of counting track pieces. A new `rct2/physics.py` walks the track with an energy-method velocity model, collects ride stats (max speed, drops, g-forces, airtime), and maps them to approximate excitement, intensity, and nausea ratings. A new `PhysicsFitness` class scores tracks on those ratings. This is the first half of the hybrid plan from the last Phase 4 entry: a cheap Python approximation during evolution, with headless OpenRCT2 as ground truth later.

**The model.** Segments carry integer RCT2 units, so the simulation converts once at the boundary and runs in meters and seconds: 3 meters per tile, 0.75 meters per height unit. The train leaves the station at chain lift speed (about 2.2 m/s). On lift segments the speed floor is the lift speed. Everywhere else the update is the energy equation: exit speed squared equals entry speed squared, plus twice gravity times the drop, minus a rolling friction term proportional to the segment's length. If speed falls below 1 m/s off-lift, the train stalls and the ride is marked incomplete, with the stall index recorded.

Segment lengths and turn radii don't exist in the segment data, so they're derived. Straight pieces get the hypotenuse of their run and rise. Turns get a radius from their displacement shape (5-tile quarter turns curve at about 2.5 tiles, 3-tile turns at 1.5), and unknown shapes fall back to a straight piece rather than raising, because the GA can propose anything. Lateral g is v squared over radius; banked turns absorb a fixed 0.67 g of it. Vertical g comes from slope angle changes between consecutive segments, approximated as an arc spanning the segment. That's the crudest part of the model, so it lives in one isolated helper that the calibration phase can replace without touching anything else.

**The ratings.** `rate()` maps stats to excitement, intensity, and nausea using a module-level `RATING_WEIGHTS` table shaped like OpenRCT2's per-ride-type contributions: base values plus weighted terms for speed, drops, g extremes, and airtime. The numbers are placeholders. The structure that matters is the penalties: intensity above 10 and lateral g above 2.8 slash excitement, which pushes the search away from rides that would rate as painful in the game. Calibration against the game is a data change, not a code change.

**The fitness.** `PhysicsFitness` implements the same protocol as `ProxyFitness`, which stays untouched and remains the default. It reuses `validate_construction` for penalties, then adds a graded stall penalty: stalling at segment 40 scores better than stalling at segment 5, so evolution has a gradient toward completing the circuit instead of a cliff. With no targets, it maximizes excitement minus overload penalties. With a `RatingTargets` argument, it scores linear distance outside requested (min, max) windows per rating, which is the interface the roadmap's "excitement above 6, intensity below 8" request will use. The CLI grew `--fitness physics` and `--target-excitement/--target-intensity/--target-nausea MIN:MAX` flags, and prints the winner's simulated stats and ratings.

**Lesson one: the fixture ride kept the model honest.** The first version stalled the real Manic Miner track three segments out of the station. Friction at 0.02 per meter ate the launch speed before the train reached the lift hill, because the model didn't know stations drive the train. Two fixes: station segments now act as powered pieces like the chain lift, and friction dropped to 0.01. This is exactly why the fixture test exists. A model that fails a ride the game runs fine is wrong, no matter how reasonable its constants look.

**Lesson two: the intensity cap bit my own test.** The rating monotonicity test asserted that a bigger hill always means more excitement. It doesn't. The bigger hill pushed intensity past 10, the cap kicked in, and excitement dropped below the smaller hill's. The model was behaving as designed and the test expectation was wrong. Good sign, actually: the penalty that's supposed to shape the search away from extreme rides demonstrably does.

**One performance note.** The first draft called `slope_state_at()` inside the simulation loop, which replays the track prefix every segment: quadratic in track length, multiplied by every fitness call in every generation. The state now steps incrementally through the loop. Fitness runs sit in evolution's hot path, so this class of mistake compounds fast.

**The numbers.** 147 tests pass, 13 of them new, covering energy limits (drop speed bounded by sqrt(2gh)), lateral g scaling with speed and shrinking with banking, drop counting, rating monotonicity below the caps, and the fixture ride completing with sane stats. A 30-generation run evolved a valid 38-segment track that completes its simulated circuit at 10.3 m/s max with approximate ratings of excitement 5.54, intensity 7.77, nausea 5.48.

**What's next.** Load an evolved track in OpenRCT2 and compare the game's ratings against the proxy's. That's the first calibration data point, and it will tell me how far the placeholder weights are from reality before any headless automation gets built.

---

## 2026-07-12 — Benchmark: evolution beats random search

The GA was producing better scores than the starting track, but that doesn't prove it's better than random generation at equal cost. I needed to know whether the complexity of crossover, mutation, and selection was earning its keep, or whether I could get the same results by generating a thousand random tracks and picking the best one.

**The setup.** Both approaches get the same evaluation budget: 1,000 fitness calls. Evolution uses a population of 50 over 19 generations (50 initial + 50×19 = 1,000 evaluations). Random search generates 1,000 tracks and keeps the best. Each approach runs 20 seeded trials, and the results get compared on mean fitness, median, range, and validity.

**The results.** Evolution wins decisively. Mean fitness is 143.3 for evolution versus -4,423.8 for random search. The random baseline is dragged down by open circuits, which get a -10,000 penalty. Evolution produces valid closed tracks 100% of the time (20/20 trials). Random search produces valid tracks 95% of the time (19/20 trials), and when it fails, it fails catastrophically.

Looking at just the valid tracks, evolution still wins. Its median is 137.5 versus 49.5 for random, and its minimum (109.0) is higher than random's median. The evolutionary process isn't just filtering out bad tracks. It's consistently finding better ones.

**Why evolution works here.** Random generation with repair can close a circuit, but it has no mechanism to improve beyond that. Evolution does. Crossover combines successful patterns from different tracks, and mutation explores variations on what already works. The repair operator helps both approaches, but only evolution uses the repair output as a building block for the next generation.

**What this means.** The GA is doing useful work. It's not just elaborately rejecting bad candidates. It's actively searching for better ones, and the tournament selection and elitism are preserving improvements across generations. That justifies the added complexity and makes further investment in the evolutionary approach worthwhile.

The benchmark script is committed at `benchmark_evolution.py`. Running it with different budgets, population sizes, or mutation rates will show where the tradeoffs sit, but the baseline comparison is clear: evolution earns its complexity.

---

## 2026-07-12 — Seeded RNG for reproducible evolution

The GA worked, but every run was a black box. If an interesting track evolved, I couldn't recreate it. If a bug appeared, I couldn't debug it. The backlog called for reproducible runs before investing in a benchmark, and that meant threading a seeded RNG through the entire pipeline.

**The change.** Every function that called `random.choice()`, `random.randint()`, or `random.sample()` now takes an `rng: random.Random` parameter. That covers `mutate()`, `crossover()`, `repair_circuit()`, `generate_random_track()` in `mutations.py`, and `_create_initial_population()`, `_tournament_select()`, `_create_offspring()`, `evolve()`, and `evolve_until()` in `evolution.py`. The CLI takes a `--rng-seed` argument. If you don't provide one, it generates a random seed and prints it, so any run can be recreated.

The pattern is mechanical. Add the parameter, replace `random.X()` with `rng.X()`, pass it down the call chain. The transformation took about an hour. The tests took longer.

**The tests.** Every test that called a random-using function broke. The fix was consistent: create `rng = random.Random(42)` at the top of each test and pass it to the function. The seed doesn't matter for individual tests; what matters is that the behavior is deterministic. I added a reproducibility test that runs `evolve()` twice with the same seed and asserts the `EvolutionStats` match exactly: same fitness, same history, same best individual.

**What it proves.** Two runs with `--rng-seed 123` produce identical output. Fitness, segment sequences, everything. That means debugging is now possible. If a track fails to place in OpenRCT2, I can recreate it. If a fitness score looks wrong, I can step through the exact same execution. The benchmark (issue #4) can now run fair trials where both the GA and random search see the same random sequence.

**What it doesn't solve.** Reproducibility across Python versions or platforms isn't guaranteed. Python's `random.Random` uses the Mersenne Twister, which is stable within a version but not contractually frozen across updates. For this project, that's fine. The goal is debugging and local comparison, not cryptographic determinism.

**The print.** The CLI prints the seed on every run, even when you don't ask for one. That line exists so you never lose an interesting result. If a track evolves with unexpectedly high fitness, the seed is right there in the terminal output. Copy it, rerun with `--rng-seed`, get the same track.

This unblocks the benchmark and makes evolution debuggable. Small change, high return.

---

## 2026-07-11 — Phase 4: The genetic algorithm learns to build real coasters

The GA is working. Tracks evolve, export to TD6, and load in OpenRCT2. Getting there required learning, the hard way, that RCT2's track system has rules the game enforces but never explains.

**The basic architecture.** Three new modules: `fitness.py` scores tracks without running the game, `mutations.py` handles insertions, deletions, replacements, and crossover, and `evolution.py` runs the loop with tournament selection and elitism. A CLI script, `evolve_coaster.py`, ties it together. The genome is just a list of segment IDs; the station segments stay fixed at the front, and the GA evolves everything after.

The first version worked on paper. Tracks closed, fitness improved over generations, the TD6 files saved correctly. Then I tried to place them in OpenRCT2.

**Lesson one: slope transitions.** The game rejected the track with "invalid height." Looking at the segment sequence, the problem was obvious once I knew to look: a `25_deg_up_to_flat` segment appeared right after a flat turn. That segment expects the track to already be climbing. You can't transition out of a slope you never entered.

RCT2 tracks have slope state. There are three: flat, up, and down. Certain segments require a specific state and produce a specific state. `flat_to_25_deg_up` requires flat and produces up. `25_deg_up` requires up and stays up. `25_deg_up_to_flat` requires up and produces flat. The GA was inserting slope pieces at random, which meant most combinations were illegal.

The fix was two parts. First, I added `count_slope_violations()` to the fitness function, which walks the track, maintains slope state, and counts every time a segment's requirement doesn't match. Heavy penalty per violation. Second, I changed the mutation operators to insert slope pieces only as complete valid sequences: `[flat_to_25_deg_up, 25_deg_up, 25_deg_up_to_flat]` as a unit, never the pieces individually. Delete and replace operations skip slope segments entirely to avoid breaking a sequence in the middle.

**Lesson two: the train needs to get up the first hill.** The next track placed successfully but the train rolled out of the station, lost momentum on the first climb, and rolled back. No chain lift.

In RCT2, chain lift is a per-segment flag, not a track-wide setting. The station segment can have it, but that only pulls the train through the station. The actual climb needs it too. I added logic to detect the first uphill sequence after the station and set `chain_lift=True` on every segment in that sequence.

**Lesson three: energy budget.** Even with chain lift on the first hill, some evolved tracks would valley: the train would drop into a low section and not have enough momentum to climb back out. The game doesn't calculate this for you. If your track goes down 10 units, across 50 segments, then back up 8 units, the friction losses might exceed what gravity gives back.

I added `estimate_energy_violations()`, which tracks elevation through the circuit. It records the highest point reached under chain lift, then checks every subsequent segment against the available energy budget, accounting for friction loss per segment. Any segment that climbs higher than the budget allows counts as a violation. The first hill having chain lift is checked separately; without it, the train has no energy to start with.

**Lesson four: bank transitions.** The last failure was subtler. The track placed, the train ran, but it looked wrong and the game complained about the layout. Banked turns were connecting directly to flat straights with no transition.

Banking works the same way as slopes. There's bank state: flat, left-banked, right-banked. A `banked_right_quarter_turn` requires right-bank state. A flat straight requires flat state. Going from one to the other without a `right_bank_to_flat` transition is illegal. The game lets you place it, but the track doesn't render correctly and the ride won't test properly.

I added `count_bank_violations()` using the same state-machine pattern as slopes, added `BANKED_SEQUENCES` to the mutation module (each one a complete flat-to-banked-turn-to-flat sequence), and updated mutations to only insert banked turns as full sequences. Same pattern, different state machine.

**Where the fitness function landed.** The proxy fitness now scores on track length (up to 50 segments), elevation changes, balanced left/right turns, and segment variety. It penalizes open circuits (-10,000), collisions (-50 per overlapping tile), going underground (-20 per unit below z=0), slope violations (-100 each), bank violations (-100 each), energy violations (-50 each), and missing chain lift on the first hill (-200). The penalties are heavy enough that no amount of positive scoring can overcome a fundamental physics violation.

The weights came from trial and error. Early versions penalized open circuits by only 1,000 points, and long tracks with lots of elevation changes would score higher despite not closing. Bumping it to 10,000 fixed that. The collision penalty needed to be high enough that self-intersecting tracks couldn't win on other merits but low enough that near-misses weren't catastrophic. 50 per tile ended up working.

**What I'd do differently.** The biggest time sink was the feedback loop: evolve, export, load in OpenRCT2, watch it fail, figure out why, fix the code, repeat. Each cycle took a few minutes and most of the failures weren't obvious from the error message alone. If I were starting over, I'd build a validation layer that catches all the game's constraints before evolution even starts, so the fitness function never sees an illegal track. Right now, the fitness function does double duty as both scorer and validator, which works but isn't clean.

**What's next.** The tracks are valid now, but they're not interesting. The fitness function rewards hills and turns but doesn't know what makes a coaster fun. The next step is either porting OpenRCT2's rating algorithm to Python (so fitness can target excitement/intensity/nausea directly) or automating the game to place tracks and read the ratings back. The second is harder but more accurate; the first is self-contained but might drift from what the game actually calculates.

For now, though: tracks evolve, tracks export, tracks run. Phase 4 is working.

---

## 2026-07-05 — Documentation, diagrams, and a design system

No code this session. I wrote down how the project works, for two audiences: myself, and whoever eventually reads about it on garlitos.com.

**The roadmap.** I wrote out the four phases and their done criteria in `docs/roadmap.md`. Nothing in there was new thinking, but putting it in one place made the shape of the project easier to hold. Phase 1 is done, Phase 2 is next, Phases 3 and 4 are still descriptions of what I want to get to.

**The RLE explainer.** I wrote `docs/rle.md` as a ground-up explanation of how RCT2's run-length encoding works, starting from what a bit is, building up through bytes and hexadecimal, and ending at the control byte mechanism. The format has two modes: a control byte below 128 means the next `c + 1` bytes are literal data; a control byte of 128 or above means the next byte repeats `257 - c` times.

Writing it out also gave us a chance to improve how the writing skill handles technical explainers. The first draft Claude produced opened with the mechanism. We caught that a reader who doesn't know what RLE is, what encoding means, or why RCT2 uses it at all gets no foothold from a control byte description. So we added a rule to the writing skill: technical explainers open with what the thing is and why it exists, then build down to the mechanics.

**The diagram.** I built an SVG of the two modes side by side using the Garlitos design system colors. It lives at `docs/assets/rle-diagram.svg` and is embedded in the RLE doc. The control byte is highlighted in olive, data bytes in warm grey, with an arrow showing what expands to what in output. I added dark mode support via CSS variables and a `prefers-color-scheme` media query inside the SVG. It only works when the SVG is inlined in HTML rather than referenced via `img`.

**Publishing structure.** I set up `docs/assets/` in this repo for source diagrams and `notes/assets/` in garlitos-site for anything that gets published. The workflow is manual. Write the doc here, copy the assets over when the note is ready to go live.

---

## 2026-06-27 — Design system

I built out a design system for the personal site using Claude Design, a separate tool from Claude Code. The process was to point it at the garlitos-site repo, let it read the codebase, and have it codify what was already there into a structured, reusable system.

The output is a set of CSS token files, reusable React components, foundation specimen cards, and a UI kit. The tokens capture the core of the brand: warm off-white paper background (`#fcfcfa`), deep olive for links and interactive elements (`#59670f`), chartreuse as a highlighter marker (`#d6f84a`), and system fonts throughout. No gradients, no shadows, no icons, no emoji. Square corners except for tag pills. Text sits on a 28px baseline grid.

The component set covers Link, Tag, Button, Breadcrumbs, ExperienceTimeline, and TopicCard. A Prose component was added to handle note body text, applying the site's type rhythm — 16px body, 1.7 line-height, hairline blockquote rule — consistently across any note. The UI kit is a click-through of the personal site: Home to Notes index to a note detail page and back.

The design system ships with a `SKILL.md` file, which makes it loadable as a skill in Claude Code sessions. The zip was extracted to `~/Projects/design-system/` so it's available across projects.

---

## 2026-06-26 — Phase 1 done. The round-trip is green.

`td6.py` is written and a real Mine Train ride decodes to a `Ride` object and re-encodes back to the same decompressed bytes. Sixteen tests passing. Phase 1 is closed.

The satisfying part: I didn't find the bug by running the code. I found it by *looking at the real file first*. Before writing a line of the decoder, I dumped the fixture's offsets in a REPL and confirmed everything the spec claimed — ride type 0x11, vehicle `AMT1`, 89 elements terminating at 0x155, 2698 bytes of remainder. All correct. But staring at it, I realized the spec's data model was quietly broken in a way that would have wasted an afternoon.

**The header-gap trap.** The spec's `Ride` dataclass names about 20 fields at specific offsets. But the header is 163 bytes (0x00–0xa2), and the bytes *between* the named fields — cost, the whole 0x08–0x4a stretch, G-forces — aren't stored anywhere. If `encode()` rebuilds the file from just the named fields, all those gap bytes vanish and the round-trip fails. The named fields are islands; the spec forgot the ocean.

The fix is the same move I already made for `remainder`: keep the raw 163-byte header blob on the `Ride`, parse named fields out of it for convenience, and on encode start from the raw header and overwrite only the named offsets. Opaque-by-default, parse what you need. As later phases understand more fields, bytes migrate from "covered by the blob" to "covered by a field" with no behavior change.

I'd internalized this lesson abstractly from the kevinburke `cosdeg` bug — "structure right, math wrong are separate questions." This was the same shape one level down: the spec's *structure* (which fields exist) was right, but its *completeness* (does it preserve every byte) was wrong, and that gap is invisible until a round-trip catches it. Verifying against the real artifact before coding is what surfaced it. That habit keeps paying for itself.

**On comparing decompressed bytes, not compressed.** Wrote that reasoning into the spec and the test comment last session; the test now leans on it for real. Our `compress()` packs runs differently than 1999-era RCT2 did, both correct, different bytes. Compare the data, not the encoding. Green.

Next is the interesting part: Phase 2, track segment geometry. Where the coaster stops being a byte array and starts being a shape in space.

---

## 2026-05-25 — Phase 1 halfway done, which is a weird place to be proud of

The RLE layer is done. Twelve tests passing, including a round-trip over a real exported ride file. I'm going to sit with that for a second, because "I wrote a decompressor" doesn't sound like much — but I had no official spec, just a community-maintained reference and a Go codebase to squint at, and the first time the round-trip test went green I felt like I'd cracked a safe.

Next is `td6.py`: the layer that turns decompressed bytes into a `Ride` dataclass and back. I already poked at the fixture in a Python REPL and confirmed the header fields parse where the spec says they should. The data's all there. Writing the actual decoder is the unglamorous mechanical work that makes everything else possible.

**What the file actually looks like**

`manic_miner_test.td6`: 3,110 bytes compressed. Decompress it and you get 3,040. Of those 3,040 bytes, only 342 are header and track elements — 89 of them, terminated cleanly at offset `0x155`. The other 2,698 bytes are entrance/exit geometry, scenery, and things I haven't figured out yet. Phase 1's answer to that is: store them as opaque bytes, write them back unchanged, don't touch them. A cowardly solution that happens to be correct for now.

The format has a very 1999 feel. `circuits_and_lift_speed` at offset `0xa2` packs the circuit count into the top 3 bits and the lift speed into the bottom 5. `control_flags` at `0x4b` is four booleans and a 3-bit load type in one byte. Every byte mattered back then. Parsing it is annoying. Understanding *why* it's packed that way is oddly clarifying — it tells you exactly what constraints the original engineers were solving for.

**The kevinburke bug**

The Go implementation I've been cross-referencing is kevinburke/rct. Its TD6 read/write structure is solid. Its geometry math has a bug that I almost missed: `cosdeg()` uses `math.Sin` instead of `math.Cos`. That's the kind of bug that compiles, runs, produces output, and makes every generated coaster geometrically wrong by exactly 90 degrees in every direction. No crash. No error. Just a coaster that is quietly, consistently incorrect.

I'm not porting that function. The segment data tables in the repo are fine — those I'll use. The math gets re-derived from scratch.

The rule I'm taking from this: when you're reading a reference implementation, "the structure is right" and "the math is right" are separate questions. They can come apart, and when they do, the bug is invisible until you already built something on top of it.

**Why round-trip before generating**

I could skip to generating coasters. It's the interesting part. But if I do and something's wrong, I have no idea whether the bug is in the generator, the encoder, or the geometry — and debugging all three at once sounds like the worst week of my year. So: prove the format layer works first, then build on top of something I trust.

This adds a phase that looks like delay. It isn't.

**The checksum I'm deliberately not solving yet**

The last 4 bytes of every `.td6` are a checksum. Phase 1 ignores them — strip on read, skip on write, compare decompressed bytes in the tests. OpenRCT2 will reject any file with a bad checksum, which means Phase 3 (loading a generated coaster in-game) doesn't work until I reverse-engineer the algorithm. The OpenRCT2 source is open. I'll find it when I need it. Solving it now would be solving it for no reason.

**Up next**

`rct2/td6.py` and `tests/test_td6.py`. Phase 1 done means one test passes: decode the fixture, re-encode it, assert the decompressed bytes match. Then Phase 2: track segment geometry, which is where things get actually interesting.

---

*This log is the raw record. The README is the polished "what and why." The portfolio page, when it exists, will tell the arc for a broader audience.*
