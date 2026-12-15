# Scheduled durable pass cadence receipt

Written 2026-12-14 from observations recorded on 2026-12-06–07, UTC.
Related delivery: [coreyfloyd/hippocampus#247](https://github.com/coreyfloyd/hippocampus/issues/247).
Measurement: [coreyfloyd/hippocampus#259](https://github.com/coreyfloyd/hippocampus/issues/259).

Two elapsed dispatches were recorded. The first reached the intended session but
encountered filing and publication refusals; filing succeeded on retry. The second
filed and published its report to Scheduled without errors. These are historical
receipts, not a new live measurement. (validated: linked observations below)

## Enrollment and configured cadence

The measured subject was the interactive Claude Code release-owner session for
hippocampus; its target was that session's single live labelled terminal. Native
session and machine identifiers are omitted. The activation comment records
package 0.16.10, activation at **2026-12-06T19:49:02Z**, a configured interval of
**14,400 seconds (four hours) from activation**, and first normal due time
**2026-12-06T23:49:02Z**. It anticipated dispatch by about 23:54Z with the then
stated five-minute job tick. (validated: [activation comment, posted
2026-12-06T19:49:12Z](https://github.com/coreyfloyd/hippocampus/issues/259#issuecomment-7463732232))

The ticket body's catch-up prerequisite was superseded by the maintainer's
direction and its removal in
[coreyfloyd/hippocampus#394](https://github.com/coreyfloyd/hippocampus/issues/394).
This observation therefore did not require a catch-up run before enrollment.
(validated: [scope update, posted
2026-12-06T08:46:04Z](https://github.com/coreyfloyd/hippocampus/issues/259#issuecomment-7454619104),
and activation comment)

## Recorded dispatch and delivery

| Event (UTC) | First elapsed dispatch | Next elapsed dispatch |
|---|---|---|
| Recorded due | 2026-12-06T23:49:02Z | 2026-12-07T03:49:02Z |
| Actual scheduler dispatch | 2026-12-06T23:50:01Z | 2026-12-07T03:50:03Z |
| Delay from recorded due | 59 seconds | 61 seconds |
| Prompt arrival | 2026-12-06T23:50:01.575Z | Not separately recorded |
| Filing result | Initially refused; retry dropped 8, carried 18 | Dropped 3, carried 18 |
| Scheduled publication | Refused on both attempts | 2026-12-07T03:50:31Z, no errors |

The first account, posted **2026-12-06T23:52:09Z**, used the first command's
**23:50:13Z** timestamp to show that the task had reached the terminal. The
correction posted **2026-12-07T00:05:21Z** distinguishes scheduler dispatch from
prompt arrival using the schedule record and transcript; it also records the next
due time. The table uses that correction, not the first command as dispatch.
The second account was posted **2026-12-07T03:50:51Z**.
(validated: [first result](https://github.com/coreyfloyd/hippocampus/issues/259#issuecomment-7467382084),
[exact-time correction](https://github.com/coreyfloyd/hippocampus/issues/259#issuecomment-7467577102),
[second result](https://github.com/coreyfloyd/hippocampus/issues/259#issuecomment-7471171111))

## Failures, correction and continuation

The first filing attempt was refused by handoff lint because a spawned-process
entry lacked `pid` and `started_at`. Nothing was filed on that attempt. Tracking
the child as an open loop allowed the retry: eight stale items were dropped with
reasons and eighteen remained carried (five current work loops and thirteen older
knowledge, lesson and decision items awaiting their approval routes). Both
publication attempts were refused because the report adapter rejected
`already_settled` and `carried_without_row`. The report remained local; filing
success did not establish Scheduled visibility. (validated: first result)

The correction records this adapter defect being folded into the scheduler change;
the activation comment identifies that change as
[coreyfloyd/hippocampus#395](https://github.com/coreyfloyd/hippocampus/issues/395).
The next account reports acceptance of both fields, three finished loops dropped
with reasons, eighteen items carried, and successful Scheduled publication.
The session's subsequent filing and publication provide evidence of continuation.
(validated: exact-time correction and second result; inferred: continuation from
successive results for the measured session)

## Evidence limits

The second account calls its dispatch the first under the new durable-due rule,
with an `active` trigger and activity within fifty minutes. It describes four
hours since the last pass, while the separately recorded due marks remain four
hours apart from activation. The comments do not reconcile the scheduling anchor
with the actual first dispatch or filing time. This receipt preserves those marks
without deriving the new policy from them. Likewise, the initial five-minute tick
expectation and later minute-level dispatch description are separate recorded
observations. (validated: activation, exact-time correction and second result)

The filing retry is not additional proof of elapsed dispatch. These comments
establish two recorded dispatches, explicit initial failures, continued work and
later Scheduled visibility; they do not establish current behavior, cache hits,
idle-session exclusion, Codex behavior, or verification of subsequent fixes.
No new observation or live action was performed for this report.
(validated: cited historical evidence and documentation-only scope)
