import dagster as dg

import rightmove.email_models
import rightmove.email_parser
from flathunt.defs.alert_stage import (
    AlertsConfig,
    AlertSource,
    queue_alerts,
    read_alerts,
)
from flathunt.defs.guards import (
    alerts_fully_parsed_result,
    alerts_yield_listings_result,
)
from flathunt.defs.resources import CacheResource, ImapResource, SmtpResource
from flathunt.sources.alert_inbox import RawAlertEmail
from flathunt.storage.parse_guard import source_fingerprint
from rightmove.email_models import RightmovePropertyAlert
from rightmove.email_parser import parse_rightmove_alert_email

__all__ = [
    "rightmove_alerts_fully_parsed",
    "rightmove_alerts_yield_listings",
    "rightmove_email_sensor",
    "rightmove_property_alerts",
]

_SENSOR_INTERVAL = 300  # seconds
# Every module the alert-email parser uses.
_PARSER_MODULES = (rightmove.email_parser, rightmove.email_models)
_PARSER_FINGERPRINT = source_fingerprint(*_PARSER_MODULES)


def _unreadable_alert(raw_email: RawAlertEmail, error: str) -> RightmovePropertyAlert:
    return RightmovePropertyAlert(
        message_id=raw_email.message_id,
        subject=raw_email.subject,
        received_at=raw_email.received_at,
        properties=[],
        parse_error=error,
    )


_SOURCE = AlertSource(
    name="rightmove",
    sender="alert.rightmove.co.uk",
    parse=parse_rightmove_alert_email,
    unreadable=_unreadable_alert,
    linked_count=lambda alert: len(alert.linked_listing_ids),
    fingerprint=_PARSER_FINGERPRINT,
    op_name="rightmove_property_alerts",
    tag_prefix="rightmove",
)


@dg.asset(group_name="rightmove_email")
def rightmove_property_alerts(
    context: dg.AssetExecutionContext,
    config: AlertsConfig,
    imap: ImapResource,
    cache: CacheResource,
) -> list[RightmovePropertyAlert]:
    return read_alerts(context, _SOURCE, config.message_ids, imap=imap, cache=cache)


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
        source=_SOURCE.name,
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
    """Queue one run for the Rightmove alert emails that need reading."""
    return queue_alerts(context, _SOURCE, imap=imap, cache=cache)
