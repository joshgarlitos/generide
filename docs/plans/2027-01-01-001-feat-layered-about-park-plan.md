---
title: "feat: Bring the Generide project story to life"
type: feat
status: draft
date: 2027-01-01
---

# A living park for the Generide About page

**For Josh’s review. Implementation awaits approval.**

## What a visitor sees

An isometric Mine Train crests a hill, drops behind trees, then reappears above a footpath. A few guests cross the midway. Water ripples near a slowly turning wheel. The train draws the eye first. The visitor can pause, start evolving a coaster, or follow the same ride into the engineering explanation below.

Use the existing [Project story page](../../demo/portfolio.html) as About. Keep its URL, navigation, section anchors, author credit, demo and source links. Give the park the full width of the opening window, with a short question and actions in a separate strip so scenery never competes with text. On phones, put the actions first and crop peripheral scenery while keeping the whole circuit visible.

## What is real

Use the featured seed 2 Mine Train as the centerpiece. The current caption reports 120 pieces, 17 × 30 tiles and 5.77 excitement in the Dec 30 study. Verify identity against the [study](../benchmarks/2026-12-29-part-rating-comparison) before reusing those numbers. Label simulated speed separately from game measurements. Preserve the reproduction link. Guests, water and the wheel are original decorative animation. No guest simulation, game sprites, live optimization, or changes to the generator.

## Implementation sequence

### U1 · Prove the alignment before drawing the park

Reproduce the ride with the study settings. Inspect the shared iso-view.js projection and Python rendering path. Export one deterministic, versioned fixture with source revision, seed, model, camera, projected track samples, cumulative distance, elapsed simulation time and depth ordering. Reuse existing calculations. Keep generation offline. Check the fixture into demo with its regeneration command and a checksum of the source design.

Prototype the steepest drop and one crossing over a plain ground plane. Interpolate by time for the lead car and by distance behind it for each following car. Wrap distance at the station. Check front and rear cars at the crossing and loop seam. If the original ride cannot be matched, keep the current figure and resolve provenance before art production.

**Exit** — the train stays on the rails through two loops, passes behind the correct span and returns without a jump. Regeneration gives the same fixture.

### U2 · Approve the still composition

Use the fixed camera from U1. Draw original pixel art in a common coordinate system. Place the station and busy midway in the foreground, quieter water on one side and a wheel on the far side. Leave the first drop clear. Separate terrain, paths, rear structures, track spans, foreground masks and moving subjects. Export a static poster from the same view.

**Review checkpoint** — compare desktop and phone stills at 1440 and 390 CSS pixels before adding ambient motion. Confirm the coaster reads first, the station is visible, and the page feels like one park. Revise the composition here while changes are cheap.

### U3 · Add movement and controls

Add a page-local module and Canvas 2D overlay to demo/portfolio.html with styling in demo/portfolio.css. Use one requestAnimationFrame clock with independent paths and cycles. Cache static artwork. Draw cars and masks in depth order. Give small guest groups staggered starts, animate water in short frame cycles, and turn the wheel slowly. Keep paths clear of supports. Avoid random changes between screenshots.

Render the poster and descriptive caption in HTML first. Swap only after a complete frame. Provide a keyboard-accessible Pause/Play button controlling all layers. Start paused for reduced motion. Suspend when hidden or offscreen and preserve explicit pause on return. On load or rendering failure keep the poster and hide unusable controls. Keep canvas decorative and links in HTML.

**Exit** — no jumps after tab changes, no moving layers when paused, and the page remains useful without JavaScript.

### U4 · Connect the scene to the engineering story

In How it works, reuse the fixture for a small track-only view. Let visitors step through the lift, drop and return with labeled buttons. Highlight the corresponding segment and show the recorded simulated speed with units. Select landmarks from verified samples. Explain why a closed circuit can still stall. Keep an equivalent text summary available without interaction. Preserve results, journal and About sections. Do not present this one ride as evidence of general performance.

**Exit** — each highlight and number maps to a fixture sample. Keyboard users can reach each example without starting animation.

### U5 · Package and verify

Register new assets in PAGE_FILES in [tools/build_demo.py](../../tools/build_demo.py) and use relative URLs under /generide/. Keep the page independent of app.js, the worker and Pyodide. Test the built site with the existing [Playwright setup](../../demo/package.json).

| Check | Pass condition |
|---|---|
| Data | Identity, increasing time, valid distances, closure, units and landmark values verified by fixture tests |
| Visual | Deterministic captures at crest, crossing and seam at 390, 768 and 1440 px show no clipping or incorrect overlap |
| Accessibility | Reduced motion, pause persistence, keyboard focus, no JS and missing fixture all retain readable content and working links |
| Performance | Proposed budgets of 1 MB compressed added initial assets and 30 fps on a representative phone. Record device and results. Reduce ambient density first if needed |
| Regression | Built page has no missing assets or engine requests. Demo still starts, story anchors resolve, and existing browser tests pass |

Ship the page and assets together after review. To roll back, restore the original featured-ride.svg figure and remove the module and added build entries. Keep the existing SVG until acceptance.

## Decisions for review

1. Is the existing featured Mine Train the right visual anchor? Using it lets visitors trace the opening scene to a measured result.
2. Is the first release complete with one park and three engineering stops? Additional cameras and interactive attractions would require more art and testing.
3. Should the still composition be reviewed before motion work? Recommended because masks and paths depend on the approved framing.
