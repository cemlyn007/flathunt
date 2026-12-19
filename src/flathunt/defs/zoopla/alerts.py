import hashlib
import logging

import dagster as dg
from pydantic import Field

from flathunt.defs.resources import ImapResource
from zoopla.imap import ZooplaImapChecker
from zoopla.models import ZooplaPropertyAlert
from zoopla.parser import parse_zoopla_alert_email

logger = logging.getLogger(__name__)

__all__ = [
    "zoopla_alerts_fully_parsed",
    "zoopla_email_sensor",
    "zoopla_property_alerts",
]

_SENSOR_INTERVAL = 300  # seconds


class ZooplaAlertsConfig(dg.Config):
    message_ids: list[str] = Field(default_factory=list)


@dg.asset(group_name="zoopla")
def zoopla_property_alerts(
    context: dg.AssetExecutionContext,
    config: ZooplaAlertsConfig,
    imap: ImapResource,
) -> list[ZooplaPropertyAlert]:
    if not config.message_ids:
        context.log.info("No message_ids provided; returning no alerts.")
        context.add_output_metadata({"alert_count": 0, "property_count": 0})
        return []

    alerts: list[ZooplaPropertyAlert] = []
    with ZooplaImapChecker(
        imap.host, imap.port, imap.username, imap.password, imap.mailbox
    ) as checker:
        for message_id in config.message_ids:
            raw_email = checker.fetch_by_message_id(message_id)
            alert = parse_zoopla_alert_email(raw_email.raw_bytes)
            alerts.append(alert)
            context.log.info(
                "Parsed %d propert(ies) from alert (type=%s, subject=%r).",
                len(alert.properties),
                alert.alert_type.value,
                alert.subject,
            )
            if alert.missing_count:
                context.log.warning(
                    "Alert %r reports %s listing(s) and links %d, but only %d parsed: "
                    "the email layout has probably changed.",
                    alert.subject,
                    alert.declared_count,
                    alert.linked_listing_count,
                    len(alert.properties),
                )
            for prop in alert.properties:
                context.log.info(
                    "  %s — %s — £%s",
                    prop.listing_id,
                    prop.address,
                    f"{prop.price_gbp:,}" if prop.price_gbp is not None else "?",
                )

    total_properties = sum(len(a.properties) for a in alerts)
    context.add_output_metadata({
        "alert_count": len(alerts),
        "property_count": total_properties,
        "missing_property_count": sum(a.missing_count for a in alerts),
    })
    return alerts


@dg.asset_check(asset=zoopla_property_alerts)
def zoopla_alerts_fully_parsed(
    zoopla_property_alerts: list[ZooplaPropertyAlert],
) -> dg.AssetCheckResult:
    """Fail when an alert email reports more listings than the parser returned.

    Zoopla changes its email layout without notice. A parser that no longer
    matches returns nothing and the run still succeeds, so this check is what
    makes the regression visible.
    """
    incomplete = [a for a in zoopla_property_alerts if a.missing_count]
    return dg.AssetCheckResult(
        passed=not incomplete,
        severity=dg.AssetCheckSeverity.ERROR,
        metadata={
            "alert_count": len(zoopla_property_alerts),
            "incomplete_alert_count": len(incomplete),
            "missing_property_count": sum(a.missing_count for a in incomplete),
            "incomplete_subjects": [a.subject for a in incomplete[:5]],
        },
    )


@dg.sensor(
    job_name="zoopla",
    minimum_interval_seconds=_SENSOR_INTERVAL,
    default_status=dg.DefaultSensorStatus.RUNNING,
)
def zoopla_email_sensor(
    context: dg.SensorEvaluationContext,
    imap: ImapResource,
) -> dg.SensorResult:
    run_requests: list[dg.RunRequest] = []
    batch_message_ids: list[str] = []

    with ZooplaImapChecker(
        imap.host, imap.port, imap.username, imap.password, imap.mailbox
    ) as checker:
        raw_emails = checker.fetch_unseen_alerts()
        new_uids: list[str] = []

        for raw_email in raw_emails:
            batch_message_ids.append(raw_email.message_id)
            new_uids.append(raw_email.uid)
            context.log.info("Batched email %r.", raw_email.message_id)

        if batch_message_ids:
            run_key = hashlib.sha256(
                "|".join(sorted(batch_message_ids)).encode()
            ).hexdigest()
            run_requests.append(
                dg.RunRequest(
                    run_key=run_key,
                    run_config=dg.RunConfig(
                        ops={
                            "zoopla_property_alerts": ZooplaAlertsConfig(
                                message_ids=batch_message_ids
                            )
                        }
                    ),
                    tags={"zoopla/batch_size": str(len(batch_message_ids))},
                )
            )
            context.log.info(
                "Queued single run for %d email(s).", len(batch_message_ids)
            )

        if new_uids:
            checker.mark_seen(new_uids)
            context.log.info("Marked %d email(s) as seen in IMAP.", len(new_uids))

    return dg.SensorResult(run_requests=run_requests)
