"""The notification stage shared by the three pipelines' notified assets."""

from collections.abc import Sequence
from pathlib import Path

import dagster as dg

from flathunt.defs.notification.email import build_html_email, send_email
from flathunt.defs.resources import CacheResource, SmtpResource
from flathunt.models import FinalProperty
from flathunt.notified_store import (
    NOTIFIED_IDS_DB,
    load_notified_ids,
    property_key,
    save_notified_ids,
)


def notify_new_properties(
    context: dg.AssetExecutionContext,
    *,
    properties: Sequence[FinalProperty],
    cache: CacheResource,
    smtp: SmtpResource,
    subject_prefix: str,
    label: str,
) -> None:
    """Email the properties nobody has been told about yet, then record them.

    IDs are recorded only once the email has been sent, so a failed send is
    retried by the next run. With no recipients nothing is recorded either:
    doing so would suppress those properties once recipients are configured.

    Args:
        context: Context of the calling asset; receives the logs and metadata.
        properties: The pipeline's final matches, already notified or not.
        cache: Locates the database of notified IDs, shared by all pipelines.
        smtp: Mail server and recipients.
        subject_prefix: Start of the email subject, before the colon.
        label: Names the pipeline in log lines.
    """
    if not smtp.to_addresses:
        context.log.warning("smtp.to_addresses is empty — skipping email notification.")
        context.add_output_metadata({
            "total_count": len(properties),
            "already_notified_count": 0,
            "new_count": 0,
        })
        return

    db_path = Path(cache.data_dir) / NOTIFIED_IDS_DB
    already_notified = load_notified_ids(db_path)
    new_properties = [p for p in properties if property_key(p) not in already_notified]
    n = len(new_properties)
    context.log.info(
        "%d %s properties, %d IDs already notified across all pipelines, %d new.",
        len(properties),
        label,
        len(already_notified),
        n,
    )

    if new_properties:
        plural = "y" if n == 1 else "ies"
        send_email(
            smtp,
            f"{subject_prefix}: {n} new propert{plural}",
            build_html_email(new_properties),
        )
        context.log.info("Email sent to %s.", ", ".join(smtp.to_addresses))

        save_notified_ids(db_path, [property_key(p) for p in new_properties])
        context.log.info("Recorded %d new %s IDs in %s.", n, label, db_path)
    else:
        context.log.info("No new %s properties — skipping email.", label)

    context.add_output_metadata({
        "total_count": len(properties),
        # Every ID in the shared database, not just those among `properties`.
        "already_notified_count": len(already_notified),
        "new_count": n,
    })
