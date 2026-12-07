"""Detach billing from the project when a budget threshold is crossed.

Google Cloud has no hard spend cap. A budget on its own only sends mail, which
is useless if the overrun happens while you are asleep or in an exam. The only
mechanism that actually stops charges is removing the billing account from the
project, which is what this does.

The budget (see ../setup.sh) publishes to a Pub/Sub topic on every threshold it
crosses; this function subscribes to that topic and unlinks billing the moment
spend passes the budget. Cloud Run, Cloud Build and Artifact Registry all stop
serving within minutes of the unlink.

This is deliberately one-way. Re-linking is a manual console action, so a
runaway cannot silently re-enable itself and start spending again.

Cost of the guard itself: a budget publishes a handful of messages per day, well
inside the Cloud Functions free tier.
"""

import base64
import json
import logging
import os

from googleapiclient import discovery

logger = logging.getLogger(__name__)

PROJECT_ID = os.environ["TARGET_PROJECT_ID"]
PROJECT_NAME = f"projects/{PROJECT_ID}"


def stop_billing(event, context):  # noqa: ARG001 - context is the GCF signature
    """Pub/Sub entry point. Unlinks billing once cost exceeds the budget."""
    payload = json.loads(base64.b64decode(event["data"]).decode("utf-8"))

    # costAmount and budgetAmount are both absent on the budget's first
    # "budget created" message, which carries only budgetDisplayName.
    if "costAmount" not in payload or "budgetAmount" not in payload:
        logger.info("Non-spend notification, ignoring: %s", payload)
        return

    cost = float(payload["costAmount"])
    budget = float(payload["budgetAmount"])

    if budget <= 0:
        logger.warning("Budget amount is %.2f; refusing to act on it.", budget)
        return

    if cost <= budget:
        logger.info("Spend %.2f of %.2f — under budget, nothing to do.", cost, budget)
        return

    billing = discovery.build("cloudbilling", "v1", cache_discovery=False)
    projects = billing.projects()

    info = projects.getBillingInfo(name=PROJECT_NAME).execute()
    if not info.get("billingAccountName"):
        logger.info("Billing already detached from %s.", PROJECT_ID)
        return

    # An empty billingAccountName is the documented way to unlink. There is no
    # separate "disable" call.
    projects.updateBillingInfo(
        name=PROJECT_NAME, body={"billingAccountName": ""}
    ).execute()
    logger.critical(
        "BILLING DISABLED on %s: spend %.2f exceeded budget %.2f.",
        PROJECT_ID, cost, budget,
    )
