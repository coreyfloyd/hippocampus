"""hippocampus's Temporal ticket workflow, for the maintainer's own ticket runs.

The maintainer's Temporal worker service loads this module (``--source <checkout>/temporal --module
hippocampus_workflow``). It is the shared ticket workflow from the maintainer's runtime with this repository's
quick check, the one AGENTS.md names for local work; CI runs the full suite on the pull request. Releases are
signed separately, so there is no deploy check step. Installing or using hippocampus never imports this module.
"""

from factory.temporal_workflows.repository import ticket_workflow

WORKFLOW_TYPE = "hippocampus-ticket"
CHECK = ["sh", "-c", "git diff --check origin/main...HEAD"
         " && python3 scripts/generate-release-metadata.py --check"
         " && python3 tests/test-fold-names.py"
         " && python3 tests/test-public-docs.py"
         " && python3 scripts/check-skill-surface.py skills"]

HippocampusTicket, WORKFLOWS, ACTIVITIES, DELIVERY_ACTIVITIES, WAIT_ACTIVITIES, CONTROL_ACTIVITIES = ticket_workflow(
    __name__, WORKFLOW_TYPE, check=CHECK, deploy_check=None)
