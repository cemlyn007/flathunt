"""Attribute extraction through Anthropic's batch API, shared by all pipelines.

``extract_attributes`` is the single entry point. It knows nothing about sites:
each pipeline describes its listings as ``ListingExtractionInput`` beforehand.
"""

import asyncio
import logging
from collections.abc import Iterator
from typing import TYPE_CHECKING, Any, cast

import dagster as dg
import httpx
import pydantic

from flathunt.extraction.client import get_client
from flathunt.extraction.models import (
    ExtractedAttributes,
    ExtractedPropertyInfo,
    FloorPlanExtraction,
    FloorPlanResult,
    ListingExtractionInput,
)
from flathunt.extraction.requests import (
    ExtractionKind,
    ExtractionRequest,
    RequestMeta,
    build_description_request,
    build_floor_plan_request,
)
from flathunt.storage.cache import ModelCache

# Only for annotations: see ``flathunt.extraction.requests``.
if TYPE_CHECKING:
    from anthropic.types.messages.batch_create_params import Request

logger = logging.getLogger(__name__)

BATCH_POLL_INITIAL_DELAY = 30  # seconds
BATCH_POLL_MAX_DELAY = 180  # seconds
BATCH_POLL_BACKOFF = 1.5


def calculate_backoff_delay(poll_count: int) -> int:
    """Calculate exponential backoff delay in seconds.

    Starts at 30s, increases by 1.5x each iteration, caps at 180s (5 min).
    """
    delay = int(BATCH_POLL_INITIAL_DELAY * (BATCH_POLL_BACKOFF**poll_count))
    return min(delay, BATCH_POLL_MAX_DELAY)


def submit_batch(
    requests: "list[Request]",
    context: dg.AssetExecutionContext,
) -> str:
    """Submit batch to Anthropic and return batch_id."""
    client = get_client()
    batch = client.messages.batches.create(requests=requests)
    context.log.info(
        "Submitted batch %s with %d requests. Will expire at %s",
        batch.id,
        len(requests),
        batch.expires_at,
    )
    return batch.id


async def poll_batch_completion(
    batch_id: str,
    context: dg.AssetExecutionContext,
) -> None:
    """Poll batch until completion, using exponential backoff."""
    client = get_client()
    poll_count = 0

    while True:
        batch = client.messages.batches.retrieve(batch_id)

        if batch.processing_status == "ended":
            context.log.info(
                "Batch %s completed. Results: succeeded=%d, errored=%d, "
                "expired=%d, canceled=%d",
                batch_id,
                batch.request_counts.succeeded,
                batch.request_counts.errored,
                batch.request_counts.expired,
                batch.request_counts.canceled,
            )
            break

        delay = calculate_backoff_delay(poll_count)
        context.log.info(
            "Batch %s still processing (%d remaining)... waiting %ds",
            batch_id,
            batch.request_counts.processing,
            delay,
        )
        await asyncio.sleep(delay)
        poll_count += 1


def extract_json_from_response(text: str) -> str:
    """Extract JSON from response, handling markdown code blocks."""
    text = text.strip()
    # Remove markdown code block markers (```json ... ```)
    if text.startswith("```"):
        # Remove opening ``` and optional language identifier
        lines = text.split("\n", 1)
        if len(lines) > 1:
            text = lines[1]
        # Remove closing ```
        text = text.removesuffix("```")
    return text.strip()


def _stream_batch_results(batch_id: str) -> Iterator[Any]:
    """Seam for tests: yields raw Anthropic batch results.

    MUST be a generator (``yield from``), not a function that returns the SDK
    iterator. The SDK's ``JSONLDecoder`` holds the streaming ``httpx2.Response``
    but NOT the ``Anthropic`` client. ``SyncHttpxClientWrapper.__del__`` closes
    the underlying socket when the client is GC'd, so if ``client`` falls out
    of scope while the iterator is still being consumed, the next stream read
    fails with ``[Errno 9] Bad file descriptor``. Capturing
    ``client`` in the generator frame keeps it alive for the whole iteration.
    See ``TestStreamBatchResultsKeepsClientAlive`` for the regression test.
    """
    client = get_client()
    yield from client.messages.batches.results(batch_id)


def _succeeded_text(result: Any) -> str:
    """Pull the text payload off an untyped Anthropic succeeded result (SDK-shape boundary)."""
    return cast(str, result.result.message.content[0].text)


def _parse_batch_results(
    batch_id: str,
    meta_by_custom_id: dict[str, RequestMeta],
    context: dg.AssetExecutionContext,
) -> tuple[dict[str, FloorPlanResult], dict[str, ExtractedPropertyInfo]]:
    floor_plans: dict[str, FloorPlanResult] = {}
    descriptions: dict[str, ExtractedPropertyInfo] = {}

    for result in _stream_batch_results(batch_id):
        meta = meta_by_custom_id.get(result.custom_id)
        if meta is None:
            logger.warning("Unknown custom_id in batch results: %s", result.custom_id)
            continue
        if result.result.type != "succeeded":
            logger.error(
                "Batch request %s %s — not cached, will retry next run.",
                result.custom_id,
                result.result.type,
            )
            continue
        try:
            json_content = extract_json_from_response(_succeeded_text(result))
            if meta.kind is ExtractionKind.FLOOR_PLAN:
                extraction = pydantic.TypeAdapter(
                    FloorPlanExtraction | None
                ).validate_json(json_content)
                if extraction is None:
                    floor_plans[meta.listing_id] = FloorPlanResult()
                elif extraction.is_empty():
                    # No area data, but below_ground may still be present — carry it.
                    floor_plans[meta.listing_id] = FloorPlanResult(
                        below_ground=extraction.below_ground
                    )
                else:
                    floor_plans[meta.listing_id] = FloorPlanResult(
                        total_sqm=extraction.get_total_sqm(),
                        breakdown_csv=extraction.get_breakdown_csv(),
                        below_ground=extraction.below_ground,
                    )
            else:
                descriptions[meta.listing_id] = pydantic.TypeAdapter(
                    ExtractedPropertyInfo
                ).validate_json(json_content)
        except (ValueError, pydantic.ValidationError):
            logger.exception(
                "Failed to parse %s result for %s.", meta.kind, result.custom_id
            )
    return floor_plans, descriptions


async def _download_images(urls: list[str]) -> list[bytes]:
    images: list[bytes] = []
    for url in urls:
        try:
            async with httpx.AsyncClient() as client:
                response = await client.get(url, timeout=30.0)
                response.raise_for_status()
            images.append(response.content)
        except Exception:
            logger.exception("Failed to download floor plan image %s — skipping.", url)
    return images


async def extract_attributes(
    inputs: list[ListingExtractionInput],
    floor_plan_cache: ModelCache[FloorPlanResult],
    description_cache: ModelCache[ExtractedPropertyInfo],
    context: dg.AssetExecutionContext,
) -> dict[str, ExtractedAttributes]:
    results: dict[str, ExtractedAttributes] = {}
    fp_misses: list[ListingExtractionInput] = []
    desc_misses: list[ListingExtractionInput] = []

    # Phase 0: cache resolve
    for inp in inputs:
        bundle = results.setdefault(inp.listing_id, ExtractedAttributes())
        if inp.needs_floor_plan and inp.floor_plan_image_urls:
            try:
                bundle.floor_plan = floor_plan_cache.get(inp.listing_id)
            except KeyError:
                fp_misses.append(inp)
        if inp.needs_description and inp.description:
            try:
                bundle.description = description_cache.get(inp.listing_id)
            except KeyError:
                desc_misses.append(inp)

    # Phase 1: collect requests
    requests: list[ExtractionRequest] = []
    for inp in fp_misses:
        images = await _download_images(inp.floor_plan_image_urls)
        if images:
            requests.append(build_floor_plan_request(inp.listing_id, images))
    requests.extend(
        build_description_request(inp.listing_id, inp.description)
        for inp in desc_misses
        if inp.description
    )

    if not requests:
        context.log.info("No extraction requests collected; skipping batch phase.")
        return results

    # Phase 2: run batch
    meta_by_custom_id: dict[str, RequestMeta] = {
        r.request["custom_id"]: r.meta for r in requests
    }
    batch_id = submit_batch([r.request for r in requests], context)
    await poll_batch_completion(batch_id, context)
    loop = asyncio.get_running_loop()
    floor_plans, descriptions = await loop.run_in_executor(
        None, lambda: _parse_batch_results(batch_id, meta_by_custom_id, context)
    )

    # Phase 3: cache writes + merge
    if floor_plans:
        floor_plan_cache.update(list(floor_plans.items()))
    if descriptions:
        description_cache.update(list(descriptions.items()))
    for listing_id, fp in floor_plans.items():
        results.setdefault(listing_id, ExtractedAttributes()).floor_plan = fp
    for listing_id, desc in descriptions.items():
        results.setdefault(listing_id, ExtractedAttributes()).description = desc

    return results
