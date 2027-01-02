# Working on Generide

## When another task exposes a problem

Leave the next person or agent enough evidence to reproduce it without the original conversation. Keep unrelated fixes out of the current branch.

1. **Check for duplicates.** Search open and closed issues, PRs and docs/solutions for the symptom, subsystem and likely cause. Add evidence to the existing issue when appropriate. Reopen or link a regression if a fix has stopped working.
2. **Capture the finding.** Use [Incidental discovery](https://github.com/joshgarlitos/generide/issues/new?template=incidental-discovery.yml). API clients and agents should use the same six fields in the issue body. Link back from the originating PR or experiment. If writing to GitHub is unavailable or unauthorized, leave a draft with those fields in the handoff. Never upload private park files, machine paths, credentials or unreviewed logs.
3. **Decide what can continue.** Pause dependent claims or release decisions if the evidence is unreliable. Continue independent work. For uncertain impact, specify the smallest probe that would resolve it. Fix in scope only if required for the original deliverable, and link the finding.
4. **Plan and implement.** Start from the issue and a current base in an isolated branch. For multi-step changes, record dependencies, exclusions, tests and rollback in the issue or a linked plan. Reproduce the failure first. Keep larger reruns and default changes independently reviewable.
5. **Verify and review.** Test the actual failure mode, including a negative case. For integrations, read back effective state from the external system. Record versions and compare the same input before and after. Use disposable fixtures. Check affected callers, prior evidence and public claims. Report what remains untested. Request independent review and keep merge, release and default changes subject to project approval.
6. **Close the loop.** Link the fix PR and verification to the issue. Use a closing keyword only for the issue resolved by that PR. Give deferred work a linked owner or next action. Preserve original research artifacts. When a lesson applies elsewhere, add the invariant, symptom and regression to docs/solutions. Revisit blocked claims only after supporting evidence is reviewed.

An observation needs an issue if it affects correctness, user outcomes, reliability or a decision, or requires independent investigation. A typo corrected in the current change does not need a separate ticket.

### Example

Forest Valley screenshots showed a rated coaster hidden under the landscape. [#99](https://github.com/joshgarlitos/generide/issues/99) isolates the terrain units and requires a native readback. [#100](https://github.com/joshgarlitos/generide/issues/100) owns the two-cohort replay. Park design can continue while the comparison stays under review.
