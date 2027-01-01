# Spike: reading a saved park's land and objects

Investigation for [#78](https://github.com/joshgarlitos/generide/issues/78), original unit U7. Can a plugin running in headless OpenRCT2 read the land and objects of a saved park so a selected region can be turned into a site for generation?

**Decision: proceed with park import.** The map read worked and a generated ride was built and rated on an unmodified copy's terrain on January 1, 2027, using OpenRCT2 0.5.3 (f503f57). This is evidence for the approach, not a claim that the production import or verification features exist yet. The next implementation work order is [import and verified fit](plans/2027-01-01-1645-feat-import-park-and-verify-site-fit-plan.md).

## What the pilot established

| Question | Finding |
| --- | --- |
| Map size and completeness | 128 × 128, 16,384 tile records; completion marker present |
| Surface and height | Read raw `baseHeight` and `slope` on every surface |
| Land ownership | Read raw ownership flags; observed 0, 32, 128, 160 |
| Water | Read `waterHeight` on surface elements; this park did not exercise a positive water value |
| Obstacles | Footpaths, tracks, entrances, walls, small and large scenery identified by element type |
| Headless isolation | Read executed with separate temporary user-data path and disposable park copy; original file and copy hashes unchanged |
| Actual-terrain placement | All 58 pieces placed, no errors or height retries, station access and train settings verified; game rated the generated track |

The existing `tools/park_probe.js` is a throwaway reader. For the successful pilot it was expanded in scratch to read the full map. Reading irrelevant properties from the wrong element type generated warnings, so the production extractor should select fields by type rather than treating all properties as valid on all elements.

### Units and coordinates

The game scripting binding returns the raw surface height, not world z. The game uses eight world-z units per one track height unit (see `rct2/oracle.py`). [MapGetCornerHeight](https://github.com/OpenRCT2/OpenRCT2/blob/f503f57/src/openrct2/world/Map.cpp) adds two height units for a raised corner, and another two on the double-height corner. Use the highest corner as the conservative ground height for an initial site import. This intentionally rejects some potentially buildable partial-clearance arrangements.

The [surface ownership mask](https://github.com/OpenRCT2/OpenRCT2/blob/f503f57/src/openrct2/world/tile_element/SurfaceElement.h) uses bit 5 (32) for owned land. Bit 7 (128) is land available for purchase; availability alone does not mean owned. Interpret flags as a bitmask, not equality to 32. Construction rights alone are not ordinary owned ground. Do not guess the meaning of a missing or unsupported record.

Map coordinates are tile indices. A selected region has a global origin; the site stores local indices relative to that origin. The current engine's heading named NORTH maps to increasing y in `rct2/geometry.py`; the successful real game placement uses direction 1 for increasing y. Keep the coordinate conversion explicit, and test all rotations before expressing actual game directions. Do not assume a label maps to the in-game camera or track-design cursor.

## Generation and independent game check

The selected 15 × 20 region contains 275 usable tiles, 16 unowned tiles and 9 obstacles using the conservative mask. A first run (seed 101, 120 generations, population 40, four-tile station, explicit rating targets) exported a construction-valid, simulated-completed ride that violated two blocked tiles. The existing fit report caught both. This illustrates why a valid track and a fitting track need separate final checks.

A second run (seed 102, 180 generations, population 48, five-tile station, default ported physics objective, different anchor) fit with zero outside, blocked or below-ground violations. It occupied a 7 × 20 bounding box with 58 segments. These two runs are a feasibility pilot, not a measured fit rate or fair comparison of the search settings.

| Result | Excitement | Intensity | Nausea |
| --- | ---: | ---: | ---: |
| Simulation estimate | 2.12 | 2.87 | 1.83 |
| Game on existing disposable flat fixture | 5.06 | 6.39 | 4.32 |
| Game on disposable copy of original park | 4.91 | 6.10 | 3.83 |

In the actual-park replay, a temporary adaptation of the existing oracle disabled its land-leveling list and set the initial direction and anchor from the site. All pieces placed, station access was verified, and the game ran a rated test lap: 375 m, 58 s, maximum speed 32 mph, four drops, maximum lateral force 2.35g. Effective mode 34, lift speed 5 mph, one train with two cars. No landscaping or changes to the source park were performed. Input hash was identical before and after. The generated TD6 was delivered privately to the owner alongside a map.

The simulation length estimate was 369 m, just below the 370 m requirement, while the actual game measured 375 m. This explains one rating penalty and is why fixed-design estimate accuracy must not be confused with good search quality. Do not alter the rating model in this import work.

**Limits of the evidence:** the oracle built pieces and placed its own verified station access. Its entrance/exit placement differs from the TD6 export's same-side layout; no actual TD6 UI installation/placement or queue connection was verified. No costs, guest routing, throughput, or visual design quality claim is made. The production oracle still uses a flat fixture; the no-leveling pilot was a scratch-only experiment.

## Safe reproduction

Use the existing repository code on a local computer with the game and an authorized saved park. Make a fresh private copy of the park and hash it. Create a new temporary game profile with only the necessary known local game configuration and the reader plugin. Run the installed binary headless with `--user-data-path` pointing to that disposable profile, collect the bounded output until `GENERIDE_DONE`, terminate only your own child process, and verify the original save hash again.

For an actual-terrain placement test, use a distinct disposable copy and an explicit anchor and rotation. Do not call the normal flattening oracle and then claim the track fits the original terrain. Verify every placement, entrance/exit, train setting and completed lap; preserve the failure if any placement is refused. Never install a plugin in the normal game profile for this workflow, never touch the player's live park, and never upload a private save/map to GitHub.

The private pilot's raw park and map are intentionally excluded from the public repository. A production importer should be tested on synthetic fixtures covering ownership flags, obstacles, slopes, non-flat stations, partial data and coordinate transforms, plus a separately authorized real-park smoke test. The plan describes the next steps.

## Decision and remaining work

- U7 read feasibility is established for the tested version.
- Implement the real-park importer (original U8) next, with final fit gating.
- Add park-copy verification without landscaping before claiming real-park fit from the normal UI.
- Add visual region selection once the data path and verifier are stable.
- Manual TD6 design-placement cursor mapping and queue access remain to be verified independently.

## First implementation verification

On January 1, 2027, the generic importer was run against the same authorized private saved-park snapshot with the existing local game configuration and a disposable profile. It imported a 15 × 20 region (300 tiles, 275 usable), with a mask, conservative heights and station anchor identical to the manually derived pilot. The source hash was unchanged. The importer did not use hard-coded pilot coordinates or dimensions; they were supplied as inputs to the generic CLI. The same module tests different map sizes, plot dimensions, offsets, ownership, terrain and obstacles, malformed/incomplete output, unsupported game versions and temporary-profile isolation.

The final export gate now retains the highest-scoring **fitting and playable** candidate independently of best overall fitness and the best fitting diagnostic. Tests reproduce the pilot's two-blocked-tile problem and a higher-scoring stalled fitting ride; neither is exported as a normal design. Older saved site runs are rechecked against the actual TD6 before download or install. Site-agnostic runs retain the previous behavior. Actual-terrain automated placement and the visual selector remain separate unimplemented work orders. Private pilot files remain local.
