# Maintain the generide project story

The [public project story](https://joshgarlitos.github.io/generide/how-it-works.html) explains generide to readers who want to try the tool or understand the engineering. The [browser demo](https://joshgarlitos.github.io/generide/) stays the primary hands-on experience.

Keep `demo/portfolio.html` as a redirect for existing bookmarks.

## What to update

A meaningful product change is an opportunity to show the result, not repeat the commit log.

| Surface | What belongs there |
| --- | --- |
| Browser demo | Playable product, current controls, clear constraints |
| Project story (`demo/how-it-works.html`) | Overview, featured design, latest experiment, selected development milestones |
| Repository README | How to try, install, and build generide; links to evidence and the story |
| Devlog and benchmark reports | Decisions, rejected approaches, exact evidence, reproduction commands |
| Issues and PRs | Scope, acceptance criteria, implementation, risks, review |

Use the existing [writing style](writing-style.md) and [design system](design/README.md). Write for players, software engineers, and portfolio readers. Explain one question at a time: what changed, why it matters, how it was tested, and what is still uncertain. Prefer a genuine artifact to decorative imagery.

## Review cycle

After a substantive merge or a completed, public experiment, check whether the story, README, or journal has become stale. A periodic check also finds missing updates. Routine maintenance does not merit a new story entry.

1. Read the merged PR or public research report, relevant issues, and evidence. Check the current branch and current live site.
2. Record the relevant observation. Distinguish merged product capability, experimental evidence under review, and planned work. A green workflow is not a written review; a successful simulation is not an in-game result.
3. Draft an update in the smallest appropriate surface. Update the same existing article if the facts change; do not append redundant diary entries for each small commit. Keep history intact with accurate dates and links to pinned evidence.
4. Choose a real ride or graph for the featured image when the story warrants one. Use the archived layout and generide's renderer. Label it as a rendering, not a game screenshot, and identify its seed and rating-model selection. Do not promise greater capability than the playable demo exhibits.
5. Validate the changed page at desktop and phone widths, exercise links, check the static build and browser tests, and inspect the published claims against their sources.
6. Prepare or update a **draft PR** for the story. Keep one active editorial draft instead of opening a new PR for each small correction. Do not merge, mark ready, release, switch a default, change hosting, or publish independently of Josh's approval.
7. After Josh merges, GitHub Actions deploys to Pages only after the existing Tests and Browser demo workflow pass. Confirm the live page and journal links before reporting publication.

At regular intervals, review the whole story for obsolete numbers or capabilities. Correct static statements rather than adding a "latest updated" timestamp without substantive changes. If there is nothing worth updating, leave the page alone.

## Reproduce the featured ride

This image is selected from the archived December 29 part-based search. To recreate it from the repository root:

```python
import json
import re
from pathlib import Path
from rct2.render import render_isometric

path = Path("docs/benchmarks/2026-12-29-part-rating-comparison/runs.jsonl")
rows = [json.loads(line) for line in path.read_text().splitlines()]
row = next(r for r in rows if r["seed"] == 2 and r["method"] == "ported")
svg = render_isometric(row["segments"], angle=1, title="Seed 2, ported rating model")
# The portfolio image is static. The interactive demo is where rides animate.
svg, count = re.subn(r'<g class="ac" data-train="1">.*?</g>', "", svg, flags=re.DOTALL)
assert count == 1
Path("demo/featured-ride.svg").write_text(svg)
```

Use a precise caption and link to the originating data. Avoid copying game sprites, fonts, or artwork.

## Publishing boundary

Keep personal, employer, customer, and nonpublic data out of the public repo. Do not publish unverified claims, private conversations, proprietary park saves, or generated content that purports to be a real game screenshot. The living story is an engineering case study, not a claim of commercial usage or business affiliation. No tracking analytics or external posting are part of this routine.
