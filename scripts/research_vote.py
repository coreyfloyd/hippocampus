#!/usr/bin/env python3
"""Plan and account for optional research votes; never dispatch agents or access sources."""
import argparse
from collections import Counter
import json
from pathlib import Path
import sys

from validate_profile import research_vote_settings, validate

ELIGIBLE = {"research-topic", "research-sources"}


def nonempty(value):
    return isinstance(value, str) and bool(value.strip())


def strings(value):
    return isinstance(value, list) and all(nonempty(item) for item in value)


def plan(settings, skill, requested, claims, recommendation=None):
    effective = research_vote_settings(settings)
    if type(requested) is not bool:
        raise ValueError("requested must be a boolean recording this run's explicit user request")
    if recommendation is not None and not nonempty(recommendation):
        raise ValueError("a voting recommendation requires a rationale")
    if not isinstance(claims, list):
        raise ValueError("claims must be an ordered list, most decisive first")
    seen_ids, seen_text = set(), set()
    for claim in claims:
        if (not isinstance(claim, dict) or not all(nonempty(claim.get(k)) for k in ("id", "text", "reason"))
                or not strings(claim.get("sources")) or not claim["sources"]
                or type(claim.get("decisive")) is not bool):
            raise ValueError("each claim needs id, exact text, sources, selection reason and decisive boolean")
        normalized = " ".join(claim["text"].split()).casefold()
        if claim["id"] in seen_ids or normalized in seen_text:
            raise ValueError("claims must have distinct identities and wording")
        seen_ids.add(claim["id"])
        seen_text.add(normalized)
    policy = effective["research_vote_policy"]
    status = ("ineligible" if skill not in ELIGIBLE else "disabled" if policy == "disabled"
              else "vote-pending" if requested else "not-requested")
    selected = claims[:effective["research_vote_claim_limit"]] if status == "vote-pending" else []
    count = effective["research_vote_verifier_count"]
    record = {**effective, "skill": skill, "requested": requested, "status": status,
              "recommendation": recommendation if skill in ELIGIBLE else None, "voting_ran": False,
              "removal_threshold": count // 2 + 1, "claims": selected,
              "dispatches": [{"claim_id": claim["id"], "verifier_id": f"c{index + 1}-v{n + 1}"}
                             for index, claim in enumerate(selected) for n in range(count)]}
    return record


def tally(planned, results):
    # Recompute identities and denominator rather than trusting edited receipts.
    expected = plan(planned, planned["skill"], planned["requested"], planned["claims"], planned["recommendation"])
    if expected != planned:
        raise ValueError("vote plan differs from its configured claims or verifier roster")
    if not isinstance(results, list):
        raise ValueError("results must be a list")
    roster = {(row["claim_id"], row["verifier_id"]) for row in planned["dispatches"]}
    identities = [(row.get("claim_id"), row.get("verifier_id")) if isinstance(row, dict) else (None, None)
                  for row in results]
    # A duplicated identity invalidates all its rows, never first/last-wins.
    counts = Counter((str(c), str(v)) for c, v in identities)
    agents = Counter(str(row.get("agent_identity")) for row in results if isinstance(row, dict))
    accepted, invalid = {}, []
    for row, pair in zip(results, identities):
        c, v = pair
        valid_id = nonempty(c) and nonempty(v)
        if (not valid_id or pair not in roster or counts[(str(c), str(v))] != 1
                or not nonempty(row.get("agent_identity")) or agents[str(row["agent_identity"])] != 1
                or row.get("judgment") not in ("supported", "refuted", "unverified")
                or not nonempty(row.get("reason")) or not strings(row.get("evidence"))
                or row.get("error") or row["judgment"] != "unverified" and not row["evidence"]):
            invalid.append({"result": row, "error": "unknown, duplicate, failed or malformed verifier result"})
        else:
            accepted[pair] = row
    missing = [row for row in planned["dispatches"] if (row["claim_id"], row["verifier_id"]) not in accepted]
    claims = []
    for claim in planned["claims"]:
        judgments = [row for (c, _), row in accepted.items() if c == claim["id"]]
        support = sum(row["judgment"] == "supported" for row in judgments)
        refute = sum(row["judgment"] == "refuted" for row in judgments)
        disposition = ("removed" if refute >= planned["removal_threshold"] else "disputed" if refute
                       else "supported" if support else "unverified")
        claims.append({**claim, "disposition": disposition, "supported": support, "refuted": refute,
                       "recommendation_eligible": disposition == "supported"})
    record = {**planned, "claims": claims, "results": results, "invalid_results": invalid,
              "missing_checks": missing, "voting_ran": bool(results),
              "status": ("vote-incomplete" if missing or invalid else "vote-complete")
              if planned["status"] == "vote-pending" else planned["status"],
              "removed_claims": [c["id"] for c in claims if c["disposition"] == "removed"],
              "no_supported_recommendation": bool(claims) and not any(
                  c["decisive"] and c["recommendation_eligible"] for c in claims)}
    return {**record, **render(record)}


def render(record):
    recommendation = record.get("recommendation")
    response = f"Recommended voting round: {recommendation}. A user request is required." if recommendation else ""
    if record["status"] == "disabled" and record["requested"]:
        response += " Voting refused: knowledge-profile policy is disabled."
    if record.get("no_supported_recommendation"):
        response += " No recommendation is supported by the selected decisive claims."
    if record["status"] == "vote-incomplete":
        response += " vote-incomplete: missing checks " + ", ".join(
            f"{row['claim_id']}/{row['verifier_id']}" for row in record["missing_checks"]) + "."
    # Retain the full structured record so evidence, dissent and missing identities remain traceable.
    text = "### Claim vote\n\n" + (response + "\n\n" if response else "")
    text += "```json\n" + json.dumps(record, indent=2, ensure_ascii=False) + "\n```\n"
    return {"response": response.strip(), "evidence_record": text}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("plan", "tally"))
    parser.add_argument("input", type=Path, help="JSON input; see the shared claim-vote procedure")
    parser.add_argument("--profile", type=Path, help="validated knowledge profile (required for plan)")
    args = parser.parse_args()
    try:
        data = json.loads(args.input.read_text())
        if args.command == "plan":
            if args.profile is None:
                parser.error("plan requires --profile")
            _, fields = validate(args.profile.expanduser())
            record = plan(fields, data["skill"], data["requested"], data["claims"], data.get("recommendation"))
            record = {**record, **render(record)}
        else:
            planned = dict(data["plan"])
            planned.pop("response", None)
            planned.pop("evidence_record", None)
            record = tally(planned, data["results"])
    except (OSError, ValueError, TypeError, KeyError) as exc:
        print(f"research-vote: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(record, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
