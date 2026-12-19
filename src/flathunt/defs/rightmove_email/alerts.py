import logging
from datetime import UTC, datetime

import dagster as dg
from pydantic import Field

import rightmove.email_models
import rightmove.email_parser
from flathunt.defs.guards import (
    alerts_fully_parsed_result,
    alerts_yield_listings_result,
    plan_alert_batch,
    settle_alerts,
)
from flathunt.defs.resources import CacheResource, ImapResource, SmtpResource
from flathunt.parse_guard import source_fingerprint
from rightmove.email_models import RightmovePropertyAlert
from rightmove.email_parser import parse_rightmove_alert_email
from rightmove.imap import RightmoveImapChecker

logger = logging.getLogger(__name__)

__all__ = [
    "rightmove_alerts_fully_parsed",
    "rightmove_alerts_yield_listings",
    "rightmove_email_sensor",
    "rightmove_property_alerts",
]

_SENSOR_INTERVAL = 300  # seconds
_SOURCE = "rightmove"
# Changes whenever the alert-email parser does, which is when emails it could
# not read are worth another attempt.
_PARSER_FINGERPRINT = source_fingerprint(rightmove.email_parser, rightmove.email_models)


def _unreadable_alert(
    message_id: str, subject: str, received_at: datetime, error: str
) -> RightmovePropertyAlert:
    """Stand in for an email that could not be read, so the guards see it."""
    return RightmovePropertyAlert(
        message_id=message_id,
        subject=subject,
        received_at=received_at,
        properties=[],
        parse_error=error,
    )


class RightmoveAlertsConfig(dg.Config):
    message_ids: list[str] = Field(default_factory=list)


@dg.asset(group_name="rightmove_email")
def rightmove_property_alerts(
    context: dg.AssetExecutionContext,
    config: RightmoveAlertsConfig,
    imap: ImapResource,
    cache: CacheResource,
) -> list[RightmovePropertyAlert]:
    if not config.message_ids:
        context.log.info("No message_ids provided; returning no alerts.")
        context.add_output_metadata({"alert_count": 0, "property_count": 0})
        return []

    alerts: list[RightmovePropertyAlert] = []
    unavailable_ids: set[str] = set()
    with RightmoveImapChecker(
        imap.host, imap.port, imap.username, imap.password, imap.mailbox
    ) as checker:
        for message_id in config.message_ids:
            try:
                raw_email = checker.fetch_by_message_id(message_id)
            except KeyError:
                context.log.warning(
                    "Alert email %r is no longer in the mailbox.", message_id
                )
                unavailable_ids.add(message_id)
                alerts.append(
                    _unreadable_alert(
                        message_id,
                        "",
                        datetime.now(UTC),
                        "email is no longer in the mailbox",
                    )
                )
                continue
            try:
                alert = parse_rightmove_alert_email(raw_email.raw_bytes)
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
                "Parsed %d propert(ies) from alert (subject=%r).",
                len(alert.properties),
                alert.subject,
            )
            if alert.missing_count:
                context.log.warning(
                    "Alert %r announces %s listing(s) and links %d, but only %d parsed: "
                    "the email layout has probably changed.",
                    alert.subject,
                    alert.declared_count,
                    len(alert.linked_listing_ids),
                    len(alert.properties),
                )
            for prop in alert.properties:
                context.log.info(
                    "  %s — %s — %s%s",
                    prop.listing_id,
                    prop.address,
                    f"£{prop.price_gbp:,}" if prop.price_gbp is not None else "?",
                    " [REDUCED]" if prop.is_reduced else "",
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


@dg.asset_check(asset=rightmove_property_alerts)
def rightmove_alerts_fully_parsed(
    context: dg.AssetCheckExecutionContext,
    cache: CacheResource,
    smtp: SmtpResource,
    rightmove_property_alerts: list[RightmovePropertyAlert],
) -> dg.AssetCheckResult:
    """Fail when an alert email reports more listings than the parser returned.

    Rightmove changes its email layout without notice. A parser that no longer
    matches returns nothing and the run still succeeds, so this check is what
    makes the regression visible. A failure is emailed to the owner.
    """
    return alerts_fully_parsed_result(
        context,
        cache=cache,
        smtp=smtp,
        check_name="rightmove_alerts_fully_parsed",
        alerts=rightmove_property_alerts,
    )


@dg.asset_check(asset=rightmove_property_alerts)
def rightmove_alerts_yield_listings(
    context: dg.AssetCheckExecutionContext,
    cache: CacheResource,
    smtp: SmtpResource,
) -> dg.AssetCheckResult:
    """Fail when a long run of Rightmove alert emails produced no listings."""
    return alerts_yield_listings_result(
        context,
        cache=cache,
        smtp=smtp,
        check_name="rightmove_alerts_yield_listings",
        source=_SOURCE,
    )


@dg.sensor(
    job_name="rightmove_email",
    minimum_interval_seconds=_SENSOR_INTERVAL,
    default_status=dg.DefaultSensorStatus.RUNNING,
)
def rightmove_email_sensor(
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

    with RightmoveImapChecker(
        imap.host, imap.port, imap.username, imap.password, imap.mailbox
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
                            "rightmove_property_alerts": RightmoveAlertsConfig(
                                message_ids=batch.message_ids
                            )
                        }
                    ),
                    tags={
                        "rightmove/batch_size": str(len(batch.message_ids)),
                        "rightmove/retried_count": str(batch.retried_count),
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
