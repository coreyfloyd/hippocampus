# Sweep handoff fixture

Captured on 2026-10-24 from a real local schema-version-2 checkpoint handoff.
Only the handoff contract fields used by the sweep are retained. All free text,
paths, session identities, timestamps, ticket references and commit identifiers
were replaced with neutral stand-ins; item types and the carried array structure
were preserved. Distinct item texts receive distinct numbered placeholders so
redaction does not collapse their identities. Spawned process details and uncommitted paths were removed.
No original session content is shipped.

The sweep command tests copy this captured structure into isolated stores and
vary individual contract fields, including deriving schema-version-1 and
untyped legacy cases. Dates, paths, and sessions in those variations are test
controls, not claims about the captured session.

# Sweep journals written by 0.22.0

`sweep-journals-0.22.0.json` holds the handoffs and act journals one planned and
one completed run of the `v0.22.0` sweep engine wrote, recorded on 2026-12-26
from handoffs derived from the fixture above, in isolated stores. The sandbox
root is written `{SANDBOX}` and the host `fixture-host`. The test writes each
handoff again and takes its file snapshot afresh, since file identity cannot be
recorded.
