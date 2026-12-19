"""Dagster-side plumbing shared by the Zoopla and Rightmove parsing guards.

Four jobs live here:

* ``plan_alert_batch`` / ``settle_alerts`` keep a ledger of alert emails that
  have been queued but not fully parsed, so an email the parser cannot read is
  kept and queued again once the parser changes.
* ``hold_back_unread`` keeps listings whose advert page could not be read out
  of the pipeline for a while, and has their alert emails queued again.
* ``alerts_fully_parsed_result`` and friends turn guard findings into asset
  check results.
* ``guard_check_result`` emails the owner when a check fails. A failed asset
  check is otherwise only visible in the Dagster UI, which nobody watches.
"""

import hashlib
import html
import time
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

import dagster as dg

from flathunt.defs.notification.email import send_email
from flathunt.defs.resources import CacheResource, SmtpResource
from flathunt.listings.model import Listing, Source
from flathunt.storage.parse_guard import (
    GUARD_DB,
    PAGE_RETRY_INTERVAL,
    RETRY_BATCH_INTERVAL,
    RETRY_BATCH_SIZE,
    ZERO_YIELD_STREAK,
    FillReport,
    IncompleteEmail,
    ParseGuardStore,
)

__all__ = [
    "AlertBatch",
    "alerts_fully_parsed_result",
    "alerts_yield_listings_result",
    "details_filled_result",
    "guard_check_result",
    "hold_back_unread",
    "open_guard_store",
    "plan_alert_batch",
    "settle_alerts",
]

_MAX_LISTED = 5


class _Logger(Protocol):
    def info(self, msg: str, *args: Any) -> None: ...
    def warning(self, msg: str, *args: Any) -> None: ...
    def exception(self, msg: str, *args: Any) -> None: ...


class _HasLog(Protocol):
    @property
    def log(self) -> _Logger: ...


class ParsedAlert(Protocol):
    """What the guards need from a parsed alert email, whichever site sent it."""

    message_id: str
    subject: str
    parse_error: str | None

    @property
    def properties(self) -> Sequence[object]: ...

    @property
    def missing_count(self) -> int: ...


def open_guard_store(cache: CacheResource) -> ParseGuardStore:
    return ParseGuardStore(Path(cache.data_dir) / GUARD_DB)


# ---------------------------------------------------------------------------
# Alert-email ledger
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class AlertBatch:
    """The alert emails one sensor tick hands to a run."""

    message_ids: list[str]
    retried_count: int
    run_key: str
    # Sensor cursor to store: when emails were last queued again.
    cursor: str | None


def plan_alert_batch(
    *,
    cache: CacheResource,
    source: str,
    fingerprint: str,
    unseen_message_ids: Sequence[str],
    cursor: str | None,
    now: float | None = None,
) -> AlertBatch | None:
    """Decide which alert emails a sensor tick should queue, and record them.

    Unread emails are always queued. Emails kept from earlier runs join them
    when they are due (see ``TrackedEmail.is_due`` and ``hold_back_unread``), at
    most RETRY_BATCH_SIZE of them every RETRY_BATCH_INTERVAL seconds.

    Returns:
        The batch to launch a run for, or None when there is nothing to do.
    """
    now = time.time() if now is None else now
    last_retry_at = float(cursor) if cursor else None
    message_ids = list(dict.fromkeys(unseen_message_ids))

    with open_guard_store(cache) as store:
        retried: list[str] = []
        if last_retry_at is None or now - last_retry_at >= RETRY_BATCH_INTERVAL:
            fresh = set(message_ids)
            # Listings wait on the page retries, so those go first.
            due = dict.fromkeys([
                *store.due_page_retries(source, now),
                *(e.message_id for e in store.due_for_retry(source, fingerprint, now)),
            ])
            retried = [m for m in due if m not in fresh][:RETRY_BATCH_SIZE]
        message_ids += retried
        if not message_ids:
            return None
        store.mark_queued(source, message_ids, fingerprint, now)

    key_parts = sorted(message_ids)
    if retried:
        # Dagster drops a run request whose key it has seen before. Emails
        # queued again must get a new key or the retry would be discarded.
        key_parts.append(f"retry:{now}")
    return AlertBatch(
        message_ids=message_ids,
        retried_count=len(retried),
        run_key=hashlib.sha256("|".join(key_parts).encode()).hexdigest(),
        cursor=str(now) if retried else cursor,
    )


def settle_alerts(
    context: _HasLog,
    *,
    cache: CacheResource,
    source: str,
    fingerprint: str,
    alerts: Sequence[ParsedAlert],
    unavailable_ids: Collection[str] = (),
    now: float | None = None,
) -> None:
    """Record what a run made of the alert emails it was handed.

    Fully parsed emails are forgotten. Incompletely parsed ones are kept,
    tied to the current parser, and are queued again when the parser changes.
    Emails that have gone from the mailbox are forgotten too: there is
    nothing left to retry.
    """
    now = time.time() if now is None else now
    present = [a for a in alerts if a.message_id not in unavailable_ids]
    incomplete = [
        IncompleteEmail(
            message_id=a.message_id,
            subject=a.subject,
            reason=a.parse_error or f"{a.missing_count} listing(s) not parsed",
        )
        for a in present
        if a.missing_count
    ]
    resolved = [a.message_id for a in present if not a.missing_count]
    with open_guard_store(cache) as store:
        store.settle(
            source,
            resolved_ids=[*resolved, *unavailable_ids],
            incomplete=incomplete,
            fingerprint=fingerprint,
            now=now,
        )
        store.record_yields(
            source, [(a.message_id, len(a.properties)) for a in present], now
        )
    if incomplete:
        context.log.warning(
            "Kept %d incompletely parsed %s alert email(s); they will be queued "
            "again when the parser changes.",
            len(incomplete),
            source,
        )


class _Card(Protocol):
    @property
    def listing_id(self) -> str: ...


class AlertWithCards(Protocol):
    """An alert email whose listings can be told apart."""

    message_id: str

    @property
    def properties(self) -> Sequence[_Card]: ...


def hold_back_unread(
    context: _HasLog,
    *,
    cache: CacheResource,
    source: Source,
    alerts: Sequence[AlertWithCards],
    candidates: Sequence[Listing],
    now: float | None = None,
) -> list[Listing]:
    """Leave out the candidates whose advert page should be tried again first.

    A page that cannot be read is often fine an hour later, and a listing is only
    emailed once. So the alert emails of an unread candidate are queued again
    every PAGE_RETRY_INTERVAL seconds. Once it has waited for UNREAD_HOLD it is
    let through as it is, so that no listing is lost.

    Args:
        context: Dagster execution context, for logging.
        cache: Locates the guard database.
        source: The site that sent the alerts.
        alerts: The alert emails of this run.
        candidates: The listings that passed the cheap filters. Those that were
            rejected already are not worth another attempt.
        now: The current time, for tests.

    Returns:
        The candidates that go on now.
    """
    now = time.time() if now is None else now
    unread = [str(listing.id) for listing in candidates if not listing.page_read]
    with open_guard_store(cache) as store:
        store.clear_page_retries(source, [alert.message_id for alert in alerts])
        if not unread:
            return list(candidates)
        held = store.hold_unread(source, unread, now)
        store.schedule_page_retry(
            source,
            [
                alert.message_id
                for alert in alerts
                if any(card.listing_id in held for card in alert.properties)
            ],
            now + PAGE_RETRY_INTERVAL,
        )
    if held:
        context.log.warning(
            "Held back %d listing(s) whose page could not be read; trying again "
            "later: %s.",
            len(held),
            ", ".join(sorted(held)),
        )
    if len(unread) > len(held):
        context.log.warning(
            "Letting %d listing(s) through without their page, after waiting for it.",
            len(unread) - len(held),
        )
    return [listing for listing in candidates if str(listing.id) not in held]


# ---------------------------------------------------------------------------
# Asset check results
# ---------------------------------------------------------------------------


def _notify_owner(
    context: _HasLog,
    *,
    cache: CacheResource,
    smtp: SmtpResource,
    check_name: str,
    problems: Sequence[str],
) -> None:
    """Email the owner about a failed check, at most once a day per check."""
    if not smtp.to_addresses:
        context.log.warning("smtp.to_addresses is empty; cannot report %s.", check_name)
        return
    now = time.time()
    with open_guard_store(cache) as store:
        if not store.notification_due(check_name, now):
            context.log.info("Owner already told about %s recently.", check_name)
            return
        items = "".join(f"<li>{html.escape(p)}</li>" for p in problems)
        body = (
            f"<p>The Flathunt check <b>{html.escape(check_name)}</b> failed. "
            "A site has probably changed its emails or pages, and listings "
            "are being missed until the parser is fixed.</p>"
            f"<ul>{items}</ul>"
            "<p>This check will not email again for 24 hours, however often "
            "it fails.</p>"
        )
        try:
            send_email(smtp, f"Flathunt: parsing check failed ({check_name})", body)
        except Exception:
            # Reporting must never be what fails a run. Nothing is recorded,
            # so the next failing run tries again.
            context.log.exception("Could not email the owner about %s.", check_name)
            return
        store.record_notification(check_name, now)
    context.log.info("Emailed the owner about %s.", check_name)


def guard_check_result(
    context: _HasLog,
    *,
    cache: CacheResource,
    smtp: SmtpResource,
    check_name: str,
    problems: Sequence[str],
    metadata: Mapping[str, Any],
) -> dg.AssetCheckResult:
    """Build a check result that fails on any problem, and tell the owner."""
    if problems:
        _notify_owner(
            context, cache=cache, smtp=smtp, check_name=check_name, problems=problems
        )
    return dg.AssetCheckResult(
        passed=not problems,
        severity=dg.AssetCheckSeverity.ERROR,
        metadata={**metadata, "problems": list(problems)},
    )


def alerts_fully_parsed_result(
    context: _HasLog,
    *,
    cache: CacheResource,
    smtp: SmtpResource,
    check_name: str,
    alerts: Sequence[ParsedAlert],
) -> dg.AssetCheckResult:
    """Fail when an alert email reports listings the parser did not return."""
    incomplete = [a for a in alerts if a.missing_count]
    problems = [
        f"{a.subject!r}: {a.parse_error}"
        if a.parse_error
        else f"{a.subject!r}: parsed {len(a.properties)}, missing {a.missing_count}"
        for a in incomplete[:_MAX_LISTED]
    ]
    if len(incomplete) > _MAX_LISTED:
        problems.append(f"... and {len(incomplete) - _MAX_LISTED} more email(s)")
    if incomplete:
        problems.insert(
            0,
            f"{len(incomplete)} of {len(alerts)} alert email(s) were not fully parsed",
        )
        problems.append(
            "These emails are kept and will be processed again automatically "
            "once the parser changes"
        )
    return guard_check_result(
        context,
        cache=cache,
        smtp=smtp,
        check_name=check_name,
        problems=problems,
        metadata={
            "alert_count": len(alerts),
            "incomplete_alert_count": len(incomplete),
            "missing_property_count": sum(a.missing_count for a in incomplete),
            "incomplete_subjects": [a.subject for a in incomplete[:_MAX_LISTED]],
        },
    )


def alerts_yield_listings_result(
    context: _HasLog,
    *,
    cache: CacheResource,
    smtp: SmtpResource,
    check_name: str,
    source: str,
) -> dg.AssetCheckResult:
    """Fail when a long run of alert emails has produced no listings at all.

    This does not trust anything the emails say about themselves, so it still
    fires if a site changes its listing links and subjects in one go.
    """
    with open_guard_store(cache) as store:
        recent = store.recent_yields(source, ZERO_YIELD_STREAK)
    barren = len(recent) >= ZERO_YIELD_STREAK and not any(recent)
    problems = (
        [f"The last {len(recent)} {source} alert emails produced no listings"]
        if barren
        else []
    )
    return guard_check_result(
        context,
        cache=cache,
        smtp=smtp,
        check_name=check_name,
        problems=problems,
        metadata={
            "recent_alert_count": len(recent),
            "recent_property_count": sum(recent),
        },
    )


def details_filled_result(
    context: _HasLog,
    *,
    cache: CacheResource,
    smtp: SmtpResource,
    check_name: str,
    report: FillReport,
) -> dg.AssetCheckResult:
    """Fail when a batch of detail pages was fetched or parsed too thinly."""
    return guard_check_result(
        context,
        cache=cache,
        smtp=smtp,
        check_name=check_name,
        problems=report.problems,
        metadata={
            "attempted_count": report.attempted,
            "failed_count": report.failed,
            "parsed_count": report.parsed,
            **{f"missing_{field}_count": n for field, n in report.missing.items()},
        },
    )
