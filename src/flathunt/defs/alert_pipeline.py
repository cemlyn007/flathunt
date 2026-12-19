"""The alert-email pipeline, built once per site from its ``AlertSource``.

A site brings its ``AlertSource`` and the asset that fetches its advert pages,
which depends on the site too much to share. ``build_alert_pipeline`` adds the
rest: the sensor, the other assets, their checks and the job.

Inside the assets the inputs have the same names for every site. The Dagster names
are derived from the source. A live deployment stores them in its run history, so
the ones in use cannot change.
"""

from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from typing import Any

import dagster as dg
from shapely.geometry.polygon import Polygon

from flathunt.commute.journey_cache import open_journey_cache
from flathunt.commute.matching import MatchedProperty, match_by_commute
from flathunt.defs.alert_stage import (
    AlertsConfig,
    AlertSource,
    queue_alerts,
    read_alerts,
)
from flathunt.defs.guards import (
    alerts_fully_parsed_result,
    alerts_yield_listings_result,
    details_filled_result,
    hold_back_unread,
)
from flathunt.defs.notification.stage import notify_new_properties
from flathunt.defs.resources import (
    CacheResource,
    ImapResource,
    QueriesResource,
    SearchCriteriaResource,
    SmtpResource,
    TflResource,
)
from flathunt.extraction.batch import extract_attributes
from flathunt.extraction.caches import open_extraction_caches
from flathunt.extraction.models import ExtractedAttributes
from flathunt.listings.fill import listing_fill_report
from flathunt.listings.filters import filter_candidates
from flathunt.listings.final import final_matches
from flathunt.listings.model import SITE_NAMES, Listing

__all__ = ["AlertPipeline", "build_alert_pipeline"]

_SENSOR_INTERVAL = 300  # seconds

# A source whatever its types: Dagster resolves the annotations of an asset when it
# is defined, so inside the assets the site's own types can only be ``Any``.
type _Source = AlertSource[Any, Any]


@dataclass(frozen=True, kw_only=True)
class AlertPipeline:
    """Every Dagster definition of one site's alert emails."""

    source: _Source

    sensor: dg.SensorDefinition
    alerts: dg.AssetsDefinition
    pages: dg.AssetsDefinition
    candidates: dg.AssetsDefinition
    matched_ids: dg.AssetsDefinition
    extracted: dg.AssetsDefinition
    matched: dg.AssetsDefinition
    notified: dg.AssetsDefinition
    extra_assets: tuple[dg.AssetsDefinition, ...]

    alerts_fully_parsed: dg.AssetChecksDefinition
    alerts_yield_listings: dg.AssetChecksDefinition
    details_filled: dg.AssetChecksDefinition

    @property
    def assets(self) -> list[dg.AssetsDefinition]:
        return [
            self.alerts,
            self.pages,
            *self.extra_assets,
            self.candidates,
            self.matched_ids,
            self.extracted,
            self.matched,
            self.notified,
        ]

    @property
    def checks(self) -> list[dg.AssetChecksDefinition]:
        return [
            self.alerts_fully_parsed,
            self.alerts_yield_listings,
            self.details_filled,
        ]


def build_alert_pipeline(
    source: _Source,
    *,
    pages: dg.AssetsDefinition,
    extra_assets: Sequence[dg.AssetsDefinition] = (),
) -> AlertPipeline:
    """Build the pipeline that turns one site's alert emails into notifications.

    Args:
        source: The site.
        pages: The asset that fetches the advert page of every listing in the
            alerts. It returns the outcomes by listing ID.
        extra_assets: Further assets of the site, to run in the same job.
    """
    alerts = _alerts_asset(source)
    candidates = _candidates_asset(source, alerts=alerts, pages=pages)
    matched_ids = _matched_ids_asset(source, candidates=candidates)
    extracted = _extracted_asset(source, matched_ids=matched_ids, pages=pages)
    matched = _matched_asset(
        source, matched_ids=matched_ids, candidates=candidates, extracted=extracted
    )
    return AlertPipeline(
        source=source,
        sensor=_sensor(source),
        alerts=alerts,
        pages=pages,
        candidates=candidates,
        matched_ids=matched_ids,
        extracted=extracted,
        matched=matched,
        notified=_notified_asset(source, matched=matched),
        extra_assets=tuple(extra_assets),
        alerts_fully_parsed=_alerts_fully_parsed_check(source, alerts=alerts),
        alerts_yield_listings=_alerts_yield_listings_check(source, alerts=alerts),
        details_filled=_details_filled_check(source, alerts=alerts, pages=pages),
    )


# ---------------------------------------------------------------------------
# Alert emails
# ---------------------------------------------------------------------------


def _sensor(source: _Source) -> dg.SensorDefinition:
    @dg.sensor(
        name=f"{source.name}_email_sensor",
        job_name=source.pipeline,
        minimum_interval_seconds=_SENSOR_INTERVAL,
        default_status=dg.DefaultSensorStatus.RUNNING,
    )
    def email_sensor(
        context: dg.SensorEvaluationContext,
        imap: ImapResource,
        cache: CacheResource,
    ) -> dg.SensorResult:
        """Queue one run for the site's alert emails that need reading."""
        return queue_alerts(context, source, imap=imap, cache=cache)

    return email_sensor


def _alerts_asset(source: _Source) -> dg.AssetsDefinition:
    @dg.asset(name=source.alerts_name, group_name=source.pipeline)
    def property_alerts(
        context: dg.AssetExecutionContext,
        config: AlertsConfig,
        imap: ImapResource,
        cache: CacheResource,
    ) -> list[Any]:
        """Fetch and parse the queued alert emails."""
        return read_alerts(context, source, config.message_ids, imap=imap, cache=cache)

    return property_alerts


def _alerts_fully_parsed_check(
    source: _Source, *, alerts: dg.AssetsDefinition
) -> dg.AssetChecksDefinition:
    check_name = f"{source.name}_alerts_fully_parsed"

    @dg.asset_check(asset=alerts, name=check_name)
    def alerts_fully_parsed(
        context: dg.AssetCheckExecutionContext,
        cache: CacheResource,
        smtp: SmtpResource,
        alerts: list[Any],
    ) -> dg.AssetCheckResult:
        """Fail when an alert email reports more listings than the parser returned.

        Sites change their email layout without notice. A parser that no longer
        matches returns nothing and the run still succeeds, so this check is what
        makes the regression visible. A failure is emailed to the owner.
        """
        return alerts_fully_parsed_result(
            context, cache=cache, smtp=smtp, check_name=check_name, alerts=alerts
        )

    return alerts_fully_parsed


def _alerts_yield_listings_check(
    source: _Source, *, alerts: dg.AssetsDefinition
) -> dg.AssetChecksDefinition:
    check_name = f"{source.name}_alerts_yield_listings"

    @dg.asset_check(asset=alerts, name=check_name)
    def alerts_yield_listings(
        context: dg.AssetCheckExecutionContext,
        cache: CacheResource,
        smtp: SmtpResource,
    ) -> dg.AssetCheckResult:
        """Fail when a long run of the site's alert emails produced no listings."""
        return alerts_yield_listings_result(
            context, cache=cache, smtp=smtp, check_name=check_name, source=source.name
        )

    return alerts_yield_listings


# ---------------------------------------------------------------------------
# Advert pages
# ---------------------------------------------------------------------------


def _details_filled_check(
    source: _Source, *, alerts: dg.AssetsDefinition, pages: dg.AssetsDefinition
) -> dg.AssetChecksDefinition:
    check_name = f"{source.name}_details_filled"

    @dg.asset_check(
        asset=pages,
        name=check_name,
        additional_ins={"alerts": dg.AssetIn(alerts.key)},
    )
    def details_filled(
        context: dg.AssetCheckExecutionContext,
        cache: CacheResource,
        smtp: SmtpResource,
        pages: dict[str, Any],
        alerts: list[Any],
    ) -> dg.AssetCheckResult:
        """Fail when the site's advert pages stop yielding their core fields.

        Sites change their pages without notice, and a page the parser no longer
        understands still produces a listing, only an empty one. A failure is
        emailed to the owner.
        """
        return details_filled_result(
            context,
            cache=cache,
            smtp=smtp,
            check_name=check_name,
            report=listing_fill_report(source.convert(alerts, pages)),
        )

    return details_filled


# ---------------------------------------------------------------------------
# Listings
# ---------------------------------------------------------------------------


def _candidates_asset(
    source: _Source, *, alerts: dg.AssetsDefinition, pages: dg.AssetsDefinition
) -> dg.AssetsDefinition:
    @dg.asset(
        name=f"{source.pipeline}_candidate_properties",
        group_name=source.pipeline,
        ins={"alerts": dg.AssetIn(alerts.key), "pages": dg.AssetIn(pages.key)},
        output_required=False,
    )
    def candidate_properties(
        context: dg.AssetExecutionContext,
        search_criteria: SearchCriteriaResource,
        cache: CacheResource,
        alerts: list[Any],
        pages: dict[str, Any],
        isochrone_intersection: list[Polygon],
    ) -> Iterator[dg.Output[list[Listing]] | dg.AssetObservation]:
        """Convert the listings of the alerts and apply the cheap filters.

        See :func:`flathunt.listings.filters.filter_candidates` for the rules. A
        listing whose page could not be read is then held back for a while, see
        :func:`flathunt.defs.guards.hold_back_unread`.

        Args:
            context: Dagster execution context.
            search_criteria: Budget, feature and size criteria.
            cache: Locates the database of held-back listings.
            alerts: The alert emails. A listing whose page could not be read is
                judged on its card alone.
            pages: Outcome of fetching each advert page, by listing ID.
            isochrone_intersection: BNG polygons defining the reachable area.

        Yields:
            The listings kept, or an observation when there are none so that
            downstream steps are skipped.
        """
        candidates, counts = filter_candidates(
            source.convert(alerts, pages),
            search_criteria,
            isochrone_intersection,
            context.log,
        )
        ready = hold_back_unread(
            context,
            cache=cache,
            source=source.name,
            alerts=alerts,
            candidates=candidates,
        )
        metadata = {**counts, "held_back_count": len(candidates) - len(ready)}
        if not ready:
            yield dg.AssetObservation(asset_key=context.asset_key, metadata=metadata)
            return
        yield dg.Output(ready, metadata=metadata)

    return candidate_properties


def _matched_ids_asset(
    source: _Source, *, candidates: dg.AssetsDefinition
) -> dg.AssetsDefinition:
    @dg.asset(
        name=f"{source.pipeline}_matched_ids",
        group_name=source.pipeline,
        ins={"candidates": dg.AssetIn(candidates.key)},
        output_required=False,
    )
    def matched_ids(
        context: dg.AssetExecutionContext,
        queries: QueriesResource,
        tfl_resource: TflResource,
        cache: CacheResource,
        candidates: list[Listing],
    ) -> Iterator[dg.Output[list[MatchedProperty]] | dg.AssetObservation]:
        """Filter the candidate listings by TfL commute times.

        See :func:`flathunt.commute.matching.match_by_commute` for the rule.

        Args:
            context: Dagster execution context.
            queries: Commute destinations with time limits.
            tfl_resource: TfL API resource providing the API key.
            cache: Cache resource providing the cache directory path.
            candidates: Listings that passed all cheap filters.

        Yields:
            The listings kept, paired with per-destination durations in minutes,
            or an observation when there are none so that downstream steps are
            skipped.
        """
        matched = match_by_commute(
            candidates,
            queries.commute_dests(),
            open_journey_cache(cache.data_dir),
            tfl_resource.api_key,
            context.log,
        )
        metadata = {"candidate_count": len(candidates), "matched_count": len(matched)}
        if not matched:
            yield dg.AssetObservation(asset_key=context.asset_key, metadata=metadata)
            return
        yield dg.Output(matched, metadata=metadata)

    return matched_ids


def _extracted_asset(
    source: _Source, *, matched_ids: dg.AssetsDefinition, pages: dg.AssetsDefinition
) -> dg.AssetsDefinition:
    @dg.asset(
        name=f"{source.pipeline}_extracted_attributes",
        group_name=source.pipeline,
        ins={
            "matched_ids": dg.AssetIn(matched_ids.key),
            "pages": dg.AssetIn(pages.key),
        },
        io_manager_key="fs_io_manager",
    )
    async def extracted_attributes(
        context: dg.AssetExecutionContext,
        cache: CacheResource,
        matched_ids: list[MatchedProperty],
        pages: dict[str, Any],
    ) -> dict[str, ExtractedAttributes]:
        """Let Claude read what the advert pages do not state.

        A listing whose page was not read is left out: there is nothing to read.
        """
        inputs = [
            extraction_input
            for listing_id in (str(matched.property_id) for matched in matched_ids)
            if (
                extraction_input := source.extraction_input(
                    listing_id, pages.get(listing_id)
                )
            )
            is not None
        ]
        caches = open_extraction_caches(
            cache.data_dir, prefix=source.extraction_cache_prefix
        )
        result = await extract_attributes(
            inputs, caches.floor_plan, caches.description, context
        )
        context.add_output_metadata({
            "matched_count": len(matched_ids),
            "extracted_count": len(result),
        })
        return result

    return extracted_attributes


def _matched_asset(
    source: _Source,
    *,
    matched_ids: dg.AssetsDefinition,
    candidates: dg.AssetsDefinition,
    extracted: dg.AssetsDefinition,
) -> dg.AssetsDefinition:
    @dg.asset(
        name=f"{source.pipeline}_matched_properties",
        group_name=source.pipeline,
        ins={
            "matched_ids": dg.AssetIn(matched_ids.key),
            "candidates": dg.AssetIn(candidates.key),
            "extracted": dg.AssetIn(extracted.key),
        },
        output_required=False,
    )
    def matched_properties(
        context: dg.AssetExecutionContext,
        search_criteria: SearchCriteriaResource,
        matched_ids: list[MatchedProperty],
        candidates: list[Listing],
        extracted: dict[str, ExtractedAttributes],
    ) -> Iterator[dg.Output[list[Listing]] | dg.AssetObservation]:
        """Complete the matched listings and apply the final filters.

        See :func:`flathunt.listings.final.final_matches` for the rules.

        Args:
            context: Dagster execution context.
            search_criteria: The floor-plan, size and below-ground criteria.
            matched_ids: Listings that passed all upstream filters, with their
                commute durations.
            candidates: The listings that passed the cheap filters.
            extracted: Attributes read by Claude, by listing ID.

        Yields:
            The listings to notify about, or an observation when there are none so
            that downstream steps are skipped.
        """
        final = final_matches(
            matched_ids, candidates, extracted, search_criteria, context.log
        )
        metadata = {"matched_count": len(matched_ids), "final_count": len(final)}
        if not final:
            yield dg.AssetObservation(asset_key=context.asset_key, metadata=metadata)
            return
        yield dg.Output(final, metadata=metadata)

    return matched_properties


def _notified_asset(
    source: _Source, *, matched: dg.AssetsDefinition
) -> dg.AssetsDefinition:
    site = SITE_NAMES[source.name]

    @dg.asset(
        name=f"{source.name}_notified_properties",
        group_name="notification",
        ins={"matched": dg.AssetIn(matched.key)},
    )
    def notified_properties(
        context: dg.AssetExecutionContext,
        cache: CacheResource,
        smtp: SmtpResource,
        matched: list[Listing],
    ) -> None:
        """Email the matches nobody has been told about yet."""
        notify_new_properties(
            context,
            properties=matched,
            cache=cache,
            smtp=smtp,
            subject_prefix=f"Flathunt ({site})",
            label=f"{site} email",
        )

    return notified_properties
