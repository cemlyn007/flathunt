import logging
from datetime import datetime

import dagster as dg
from pydantic import Field

import zoopla.alert_parser
import zoopla.listing_id
import zoopla.models
from flathunt.alert_inbox import AlertInboxChecker
from flathunt.defs.guards import (
    alerts_fully_parsed_result,
    alerts_yield_listings_result,
    plan_alert_batch,
    settle_alerts,
)
from flathunt.defs.resources import CacheResource, ImapResource, SmtpResource
from flathunt.parse_guard import source_fingerprint
from zoopla.alert_parser import parse_zoopla_alert_email
from zoopla.models import AlertType, ZooplaPropertyAlert

logger = logging.getLogger(__name__)

__all__ = [
    "zoopla_alerts_fully_parsed",
    "zoopla_alerts_yield_listings",
    "zoopla_email_sensor",
    "zoopla_property_alerts",
]

_SENSOR_INTERVAL = 300  # seconds
_SOURCE = "zoopla"
# Part of the From address that identifies this site's alert emails.
_ALERT_SENDER = "propertyalerts"
# Changes whenever the alert-email parser does, which is when emails it could
# not read are worth another attempt. Lists every module that parser uses, and
# not the listing-page parser, which has no say in how emails are read.
_PARSER_MODULES = (zoopla.alert_parser, zoopla.listing_id, zoopla.models)
_PARSER_FINGERPRINT = source_fingerprint(*_PARSER_MODULES)


def _unreadable_alert(
    message_id: str, subject: str, received_at: datetime, error: str
) -> ZooplaPropertyAlert:
    """Stand in for an email that could not be read, so the guards see it."""
    return ZooplaPropertyAlert(
        message_id=message_id,
        subject=subject,
        received_at=received_at,
        alert_type=AlertType.NEW_LISTING,
        properties=[],
        parse_error=error,
    )


class ZooplaAlertsConfig(dg.Config):
    message_ids: list[str] = Field(default_factory=list)


@dg.asset(group_name="zoopla")
def zoopla_property_alerts(
    context: dg.AssetExecutionContext,
    config: ZooplaAlertsConfig,
    imap: ImapResource,
    cache: CacheResource,
) -> list[ZooplaPropertyAlert]:
    if not config.message_ids:
        context.log.info("No message_ids provided; returning no alerts.")
        context.add_output_metadata({"alert_count": 0, "property_count": 0})
        return []

    alerts: list[ZooplaPropertyAlert] = []
    unavailable_ids: set[str] = set()
    with AlertInboxChecker(
        imap.host,
        imap.port,
        imap.username,
        imap.password,
        imap.mailbox,
        sender=_ALERT_SENDER,
    ) as checker:
        for message_id in config.message_ids:
            try:
                raw_email = checker.fetch_by_message_id(message_id)
            except KeyError:
                context.log.warning(
                    "Alert email %r is no longer in the mailbox; dropping it.",
                    message_id,
                )
                unavailable_ids.add(message_id)
                continue
            try:
                alert = parse_zoopla_alert_email(raw_email.raw_bytes)
            except Exception as exc:
                # One unreadable email must not cost the rest of the batch.
                # It is kept and reported instead of failing the run.
                context.log.exception("Could not parse alert email %r.", message_id)
                alert = _unreadable_alert(
                    message_id,
                    raw_email.subject,
                    raw_email.received_at,
                    f"{type(exc).__name__}: {exc}",
                )
            if alert.message_id != message_id:
                # The ledger of queued emails is keyed by the ID the sensor
                # queued, so the alert must carry exactly that one.
                alert = alert.model_copy(update={"message_id": message_id})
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
    settle_alerts(
        context,
        cache=cache,
        source=_SOURCE,
        fingerprint=_PARSER_FINGERPRINT,
        alerts=alerts,
        unavailable_ids=unavailable_ids,
    )
    return alerts


@dg.asset_check(asset=zoopla_property_alerts)
def zoopla_alerts_fully_parsed(
    context: dg.AssetCheckExecutionContext,
    cache: CacheResource,
    smtp: SmtpResource,
    zoopla_property_alerts: list[ZooplaPropertyAlert],
) -> dg.AssetCheckResult:
    """Fail when an alert email reports more listings than the parser returned.

    Zoopla changes its email layout without notice. A parser that no longer
    matches returns nothing and the run still succeeds, so this check is what
    makes the regression visible. A failure is emailed to the owner.
    """
    return alerts_fully_parsed_result(
        context,
        cache=cache,
        smtp=smtp,
        check_name="zoopla_alerts_fully_parsed",
        alerts=zoopla_property_alerts,
    )


@dg.asset_check(asset=zoopla_property_alerts)
def zoopla_alerts_yield_listings(
    context: dg.AssetCheckExecutionContext,
    cache: CacheResource,
    smtp: SmtpResource,
) -> dg.AssetCheckResult:
    """Fail when a long run of Zoopla alert emails produced no listings."""
    return alerts_yield_listings_result(
        context,
        cache=cache,
        smtp=smtp,
        check_name="zoopla_alerts_yield_listings",
        source=_SOURCE,
    )


@dg.sensor(
    job_name="zoopla",
    minimum_interval_seconds=_SENSOR_INTERVAL,
    default_status=dg.DefaultSensorStatus.RUNNING,
)
def zoopla_email_sensor(
    context: dg.SensorEvaluationContext,
    imap: ImapResource,
    cache: CacheResource,
) -> dg.SensorResult:
    """Queue one run for every unread alert email, plus any kept ones now due.

    Emails are marked read here, before they are parsed. What stops a broken
    parse from losing them is the ledger behind ``plan_alert_batch``: every
    queued email stays on it until a run reports it fully parsed.
    """
    run_requests: list[dg.RunRequest] = []

    with AlertInboxChecker(
        imap.host,
        imap.port,
        imap.username,
        imap.password,
        imap.mailbox,
        sender=_ALERT_SENDER,
    ) as checker:
        raw_emails = checker.fetch_unseen_alerts()
        for raw_email in raw_emails:
            context.log.info("Batched email %r.", raw_email.message_id)

        batch = plan_alert_batch(
            cache=cache,
            source=_SOURCE,
            fingerprint=_PARSER_FINGERPRINT,
            unseen_message_ids=[e.message_id for e in raw_emails],
            cursor=context.cursor,
        )
        if batch is not None:
            run_requests.append(
                dg.RunRequest(
                    run_key=batch.run_key,
                    run_config=dg.RunConfig(
                        ops={
                            "zoopla_property_alerts": ZooplaAlertsConfig(
                                message_ids=batch.message_ids
                            )
                        }
                    ),
                    tags={
                        "zoopla/batch_size": str(len(batch.message_ids)),
                        "zoopla/retried_count": str(batch.retried_count),
                    },
                )
            )
            context.log.info(
                "Queued single run for %d email(s), %d of them kept from earlier runs.",
                len(batch.message_ids),
                batch.retried_count,
            )

        new_uids = [e.uid for e in raw_emails]
        if new_uids:
            checker.mark_seen(new_uids)
            context.log.info("Marked %d email(s) as seen in IMAP.", len(new_uids))

    return dg.SensorResult(
        run_requests=run_requests,
        cursor=batch.cursor if batch is not None else context.cursor,
    )
