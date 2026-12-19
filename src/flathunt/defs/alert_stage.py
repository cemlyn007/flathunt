"""The alert-email stage, written once for every site that sends alerts.

``flathunt.defs.alert_pipeline`` builds each site's sensor and asset, whose
bodies are here:

* ``queue_alerts`` is the sensor: find unread emails, put them on the ledger,
  request one run for them and mark them as seen.
* ``read_alerts`` is the asset: fetch those emails again, parse them and tell
  the ledger what became of each.

What differs between sites, here and in the later stages, is held in an
``AlertSource``.
"""

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Protocol, Self

import dagster as dg
from pydantic import Field

from flathunt.defs.guards import ParsedAlert, plan_alert_batch, settle_alerts
from flathunt.defs.resources import CacheResource, ImapResource
from flathunt.extraction.models import ListingExtractionInput
from flathunt.listings.model import Listing, Source
from flathunt.sources.alert_inbox import AlertInboxChecker, RawAlertEmail

__all__ = ["AlertSource", "AlertsConfig", "SiteAlert", "queue_alerts", "read_alerts"]


class AlertsConfig(dg.Config):
    """Run config of an alerts asset: the emails to read, by Message-ID.

    ``scripts/unmark_failed_email_runs.py`` looks the field up by name in past
    runs, so it cannot be renamed.
    """

    message_ids: list[str] = Field(default_factory=list)


class _AlertListing(Protocol):
    @property
    def listing_id(self) -> str: ...

    @property
    def address(self) -> str | None: ...

    @property
    def price_gbp(self) -> int | None: ...


class SiteAlert(ParsedAlert, Protocol):
    """What this stage needs from a site's parsed alert email."""

    declared_count: int | None

    @property
    def properties(self) -> Sequence[_AlertListing]: ...

    def model_copy(
        self, *, update: Mapping[str, Any] | None = None, deep: bool = False
    ) -> Self: ...


@dataclass(frozen=True, kw_only=True)
class AlertSource[AlertT: SiteAlert, PageT]:
    """One site that sends alert emails, and all its pipeline needs to know.

    ``AlertT`` is the site's parsed alert email and ``PageT`` the outcome of
    fetching one of its advert pages.
    """

    # Names the site on the ledger in parse_guard.db, in the run tags and in the
    # names of its alerts asset, checks, sensor and notified asset.
    name: Source
    # Names the job and asset group, and starts the names of the assets between
    # reading the adverts and notifying. Rightmove needs more than the site's name
    # here, to tell its emails from its search.
    pipeline: str

    # Part of the From address that identifies this site's alert emails.
    sender: str
    parse: Callable[[bytes], AlertT]
    # Builds the stand-in for an email ``parse`` raised on, from the email and
    # a description of the error, so that the guards see it.
    unreadable: Callable[[RawAlertEmail, str], AlertT]
    # Distinct listings the email links to, whether or not they were parsed.
    linked_count: Callable[[AlertT], int]
    # Changes whenever the alert-email parser does, which is when emails it
    # could not read are worth another attempt. Work it out when the module is
    # imported: it must describe the parser that is running, not the files on
    # disk by the time an email is read.
    fingerprint: str

    # Converts the alerts, and the advert pages by listing ID, to one listing each.
    convert: Callable[[Iterable[AlertT], Mapping[str, PageT]], list[Listing]]
    # Says what Claude should read for a listing, given its ID and advert page, or
    # None if the page was not read.
    extraction_input: Callable[[str, PageT | None], ListingExtractionInput | None]
    # Starts the file names of the caches of what Claude read. Listing IDs are
    # only unique within a site, so each site needs its own.
    extraction_cache_prefix: str

    @property
    def alerts_name(self) -> str:
        """The name of the alerts asset and of its op, which is configured by name."""
        return f"{self.name}_property_alerts"


def _open_inbox(imap: ImapResource, source: AlertSource[Any, Any]) -> AlertInboxChecker:
    return AlertInboxChecker(
        imap.host,
        imap.port,
        imap.username,
        imap.password,
        imap.mailbox,
        sender=source.sender,
    )


# ---------------------------------------------------------------------------
# Sensor
# ---------------------------------------------------------------------------


def queue_alerts(
    context: dg.SensorEvaluationContext,
    source: AlertSource[Any, Any],
    *,
    imap: ImapResource,
    cache: CacheResource,
) -> dg.SensorResult:
    """Queue one run for every unread alert email, plus any kept ones now due.

    Emails are marked read here, before they are parsed. What stops a broken
    parse from losing them is the ledger behind ``plan_alert_batch``: every
    queued email stays on it until a run reports it fully parsed. They must
    therefore be on the ledger before they are marked.
    """
    run_requests: list[dg.RunRequest] = []

    with _open_inbox(imap, source) as checker:
        raw_emails = checker.fetch_unseen_alerts()
        for raw_email in raw_emails:
            context.log.info("Batched email %r.", raw_email.message_id)

        batch = plan_alert_batch(
            cache=cache,
            source=source.name,
            fingerprint=source.fingerprint,
            unseen_message_ids=[e.message_id for e in raw_emails],
            cursor=context.cursor,
        )
        if batch is not None:
            run_requests.append(
                dg.RunRequest(
                    run_key=batch.run_key,
                    run_config=dg.RunConfig(
                        ops={
                            source.alerts_name: AlertsConfig(
                                message_ids=batch.message_ids
                            )
                        }
                    ),
                    tags={
                        f"{source.name}/batch_size": str(len(batch.message_ids)),
                        f"{source.name}/retried_count": str(batch.retried_count),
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


# ---------------------------------------------------------------------------
# Asset
# ---------------------------------------------------------------------------


def read_alerts[AlertT: SiteAlert](
    context: dg.AssetExecutionContext,
    source: AlertSource[AlertT, Any],
    message_ids: Sequence[str],
    *,
    imap: ImapResource,
    cache: CacheResource,
) -> list[AlertT]:
    """Fetch and parse the queued alert emails, and settle them on the ledger.

    An email that cannot be parsed is returned as a stand-in with its
    ``parse_error`` set. One that has gone from the mailbox is left out.
    """
    if not message_ids:
        context.log.info("No message_ids provided; returning no alerts.")
        context.add_output_metadata({"alert_count": 0, "property_count": 0})
        return []

    alerts: list[AlertT] = []
    unavailable_ids: set[str] = set()
    with _open_inbox(imap, source) as checker:
        for message_id in message_ids:
            try:
                raw_email = checker.fetch_by_message_id(message_id)
            except KeyError:
                context.log.warning(
                    "Alert email %r is no longer in the mailbox; dropping it.",
                    message_id,
                )
                unavailable_ids.add(message_id)
                continue
            alert = _parse_alert(context, source, message_id, raw_email)
            _log_alert(context, source, alert)
            alerts.append(alert)

    context.add_output_metadata({
        "alert_count": len(alerts),
        "property_count": sum(len(a.properties) for a in alerts),
        "missing_property_count": sum(a.missing_count for a in alerts),
    })
    settle_alerts(
        context,
        cache=cache,
        source=source.name,
        fingerprint=source.fingerprint,
        alerts=alerts,
        unavailable_ids=unavailable_ids,
    )
    return alerts


def _parse_alert[AlertT: SiteAlert](
    context: dg.AssetExecutionContext,
    source: AlertSource[AlertT, Any],
    message_id: str,
    raw_email: RawAlertEmail,
) -> AlertT:
    try:
        alert = source.parse(raw_email.raw_bytes)
    except Exception as exc:
        # One unreadable email must not cost the rest of the batch. It is kept
        # and reported instead of failing the run.
        context.log.exception("Could not parse alert email %r.", message_id)
        alert = source.unreadable(raw_email, f"{type(exc).__name__}: {exc}")
    if alert.message_id != message_id:
        # The ledger of queued emails is keyed by the ID the sensor queued, so
        # the alert must carry exactly that one.
        alert = alert.model_copy(update={"message_id": message_id})
    return alert


def _log_alert[AlertT: SiteAlert](
    context: dg.AssetExecutionContext, source: AlertSource[AlertT, Any], alert: AlertT
) -> None:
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
            source.linked_count(alert),
            len(alert.properties),
        )
    for prop in alert.properties:
        context.log.info(
            "  %s — %s — %s",
            prop.listing_id,
            prop.address,
            f"£{prop.price_gbp:,}" if prop.price_gbp is not None else "£?",
        )
