# pickup-filing-off-chain.json

Recorded output of the standard chain in `tests/test_pickup_filing.py` (`chain_outcome` with no
configuration): pickup's report keys, the successor's ledger and its next handoff. It was produced by
running that function against the package as it was before pickup filing existed (commit 65ea128),
so the filing-off test compares today's behaviour with the recorded one, not the new code with
itself. Times are replaced by `TIME` and the temporary directory by `ROOT`. Re-record it only
for a deliberate change to pickup or checkpoint output.
