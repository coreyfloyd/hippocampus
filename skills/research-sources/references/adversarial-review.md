# Adversarial review

After drafting research-topic, feature-research or feedback-research, dispatch
exactly one separate agent before delivery. The researcher cannot review their
own report. Use the runtime's supported agent dispatch and local execution
policy: Claude Code and Codex follow this same brief and result contract. If
dispatch is unavailable, record the review as incomplete and report that blocker;
do not silently substitute a self-review or label an unreviewed draft complete.
This is not a vote; do not launch a panel or additional reviewers.

Give the reviewer the original user question, relevant setup/projects/work,
search plan and coverage receipts, draft report, cited past decisions with their
original scope, installed-capability evidence, and source links or excerpts.
The reviewer reads evidence independently and returns findings; it does not
rewrite the report or execute recommendations. It may make targeted source
reads to resolve a suspected gap. No further agent delegation.

Attack these in order, before spending effort checking individual facts:

1. **Actual question** — does the report answer what the user actually asked
   first, including the implication or decision they care about?
2. **Right questions** — are the questions being researched the useful ones for
   this user's setup, projects and work, or is the framing missing what matters?
3. **Search coverage** — which planned angles were missed or dismissed without
   evidence, especially catalogs, past decisions, installed tools and complaints?
   Does each claim that something does not exist name the catalog listings it
   rests on, and does the report answer for every vendor or tool the question names?
4. **Past decisions** — does a recommendation stretch a prior decision beyond
   its recorded scope or treat a new tradeoff as already settled?
5. **Decisive claims** — spot-check the few claims the recommendation rests on
   against their underlying sources. Mark verified, unverified, contradicted or
   overstated and explain the consequence for the recommendation.

Return findings with evidence and the correction needed, or an explicit
no-findings result and what was checked. The researcher resolves findings with
targeted searches and edits. Keep unresolved disagreements and unavailable
evidence visible; narrow or qualify recommendations they affect. Do not repeat
the review or turn it into a voting round.

Record an **Adversarial review** section in the report: reviewer identity,
findings, what changed because of each finding (or why no change was made), and
any unresolved limitation. Record no findings explicitly when appropriate. In a
research-topic artifact, put this in the Evidence Record with the decisive claim
checks. This replaces the NotebookLM-only claim check: NotebookLM remains the
source and synthesis layer, not the independent reviewer.
