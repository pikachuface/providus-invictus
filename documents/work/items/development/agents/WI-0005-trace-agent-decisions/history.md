# Trace trial history (WI-0005)

Follow the [offline report](README.md) from the original decision
to the checks on the VLAN fixture in [PR #29][subject] (WI-0004).

<details open>
<summary><strong>Contents</strong></summary>

- [The offline decision](#the-offline-decision)
- [The first report](#the-first-report)
- [All four views](#all-four-views)
- [The timed question](#the-timed-question)

</details>

## The offline decision

The [original plan at `4da5c29`][plan] recorded the owner’s
approval for one offline generator after the independent design
recheck cleared all blockers. Both the implementation checks and
the timed trial were still pending.

A request, a suggestion and a review could each come from a
different conversation. The generator would bring explicitly
selected evidence together in one self-contained HTML file.
The trial would use existing records on the Linux workstation
without new telemetry or live services.

## The first report

The report in [PR #30][initial] opened on **Changes**. The
[first checks][initial-checks] compared the VLAN tests before
and after the switch to a shared `lease_macs` fixture.

The coordinator independently checked the private report against
the original and revised Git hunks. It covered **five changes and
14 observations**, with explicit limits on coverage. The findings
were distinct, with the editor’s patch and review recorded.

Synthetic tests covered copied origins, changed and malformed
records and hidden messages. In Firefox offline, the private file
passed checks for Back, Forward, empty results and restoring the
filter. Hostile synthetic text stayed inert with zero resource
requests. The highlight was visible at 112,000 characters.

## All four views

[PR #31][activity] added **Agents**, **Activity** and
**Instructions** alongside **Changes**. It merged into the
branch for #30 after #30 had reached `main`. [PR #33][recovery]
brought the original #31 commits to `main` in [`c9d6dff`][merge].

The coordinator’s [working tree checks][activity-checks] covered
**11 selected changes across all five commits** in PR #29.

The report showed observed settings for all four child agents.
It marked sent assignments and requested settings as unavailable
and flagged uncertain event order in the coordinator’s replayed
history. Convention passages matched both the pinned Git revision
and the original text the agents received.

Token counts matched for all five selected intervals and stayed
unchanged after later activity was appended. The report gave no
total cost. It distinguished claims, observed execution, review
rechecks and an independent rerun.

With only the HTML file available in isolated Firefox, the
coordinator verified all four views, search, every internal link
and browser history. A 106,136-character historical excerpt opened
at the matching instruction.

## The timed question

The question asked who requested the behaviour, who suggested
the approach and who checked the result.

**AI proxy only** — A fresh reviewer agent saw only the question
and an unedited image of the opening Firefox viewport and identified
all three roles **2.8 seconds** after the image became available.

The [human trial][trial] starts when an unfamiliar reader opens
the report. It was still pending at this stage.

[trial]: README.md#run-the-human-trial
[subject]: https://github.com/pikachuface/magnum-opus-archive/pull/29
[plan]:
  https://github.com/pikachuface/magnum-opus-archive/blob/4da5c2943e18aefb03d3debbec5f2d039552e57c/docs/tracker/work-items/development/agents/WI-0005-trace-agent-decisions/README.md#agreed-scope
[initial]: https://github.com/pikachuface/magnum-opus-archive/pull/30
[initial-checks]:
  https://github.com/pikachuface/magnum-opus-archive/blob/c809b44e22a22dd5725371bcfe45e8f386770119/docs/tracker/work-items/development/agents/WI-0005-trace-agent-decisions/README.md#pr-1--trace-the-vlan-fixture
[activity]: https://github.com/pikachuface/magnum-opus-archive/pull/31
[recovery]: https://github.com/pikachuface/magnum-opus-archive/pull/33
[merge]:
  https://github.com/pikachuface/magnum-opus-archive/commit/c9d6dff36a761edc88562d509762c153e89eb530
[activity-checks]:
  https://github.com/pikachuface/magnum-opus-archive/blob/68ddfe6aecc15600f5da6511ca1d07842f74d734/docs/tracker/work-items/development/agents/WI-0005-trace-agent-decisions/README.md#pr-2--complete-the-trial
