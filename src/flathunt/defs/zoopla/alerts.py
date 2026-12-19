import dagster as dg

import zoopla.alert_parser
import zoopla.listing_id
import zoopla.models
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
from zoopla.alert_parser import parse_zoopla_alert_email
from zoopla.models import AlertType, ZooplaPropertyAlert

__all__ = [
    "zoopla_alerts_fully_parsed",
    "zoopla_alerts_yield_listings",
    "zoopla_email_sensor",
    "zoopla_property_alerts",
]

_SENSOR_INTERVAL = 300  # seconds
# Every module the alert-email parser uses, and not the listing-page parser,
# which has no say in how emails are read.
_PARSER_MODULES = (zoopla.alert_parser, zoopla.listing_id, zoopla.models)
_PARSER_FINGERPRINT = source_fingerprint(*_PARSER_MODULES)


def _unreadable_alert(raw_email: RawAlertEmail, error: str) -> ZooplaPropertyAlert:
    return ZooplaPropertyAlert(
        message_id=raw_email.message_id,
        subject=raw_email.subject,
        received_at=raw_email.received_at,
        alert_type=AlertType.NEW_LISTING,
        properties=[],
        parse_error=error,
    )


_SOURCE = AlertSource(
    name="zoopla",
    sender="propertyalerts",
    parse=parse_zoopla_alert_email,
    unreadable=_unreadable_alert,
    linked_count=lambda alert: alert.linked_listing_count,
    fingerprint=_PARSER_FINGERPRINT,
    op_name="zoopla_property_alerts",
    tag_prefix="zoopla",
)


@dg.asset(group_name="zoopla")
def zoopla_property_alerts(
    context: dg.AssetExecutionContext,
    config: AlertsConfig,
    imap: ImapResource,
    cache: CacheResource,
) -> list[ZooplaPropertyAlert]:
    return read_alerts(context, _SOURCE, config.message_ids, imap=imap, cache=cache)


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
        source=_SOURCE.name,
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
    """Queue one run for the Zoopla alert emails that need reading."""
    return queue_alerts(context, _SOURCE, imap=imap, cache=cache)
