"""The prompts, and the batch requests that carry them."""

import base64
import re
from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING, Any, cast

import pydantic

from flathunt.extraction.client import MODEL, build_output_config, detect_image_format
from flathunt.extraction.models import ExtractedPropertyInfo, FloorPlanExtraction

# The Anthropic request types are TypedDicts, so they are only needed by the type
# checker: at runtime a request is a plain dict. Keeping them out of the runtime
# imports means loading this package does not load the Anthropic SDK, which every
# Dagster process would otherwise pay for. The client itself is imported on
# first use, in ``flathunt.extraction.client.get_client``.
if TYPE_CHECKING:
    from anthropic.types.message_create_params import OutputConfigParam
    from anthropic.types.message_param import MessageParam
    from anthropic.types.messages.batch_create_params import Request


class ExtractionKind(StrEnum):
    FLOOR_PLAN = "floor_plan"
    DESCRIPTION = "description"


class RequestMeta(pydantic.BaseModel):
    kind: ExtractionKind
    listing_id: str


@dataclass(frozen=True)
class ExtractionRequest:
    meta: RequestMeta
    request: "Request"


FLOOR_PLAN_PROMPT = (
    "You are shown one or more images that are all floor plan pages for a SINGLE "
    "property. Considering ALL of them together, determine the floor area(s):\n"
    "\n"
    "1. If a TOTAL floor area is clearly labeled in any image (e.g. 'Total: 93 sqm', "
    "'Gross: 100 m²'): return the total value and units.\n"
    "2. If only individual floor/room sizes are shown across the images with NO "
    "total: return a breakdown with each floor's usable internal area and units.\n"
    "3. If no size information is shown or it is too ambiguous/complex: return null "
    "for total, null for breakdown, and null for units.\n"
    "\n"
    "For usable area, exclude balconies, terraces, gardens, attics, and rooms with "
    "ceiling height below 1.5m. Prefer sq m if both units are present."
    "\n\n"
    "Separately, set below_ground based on the property's MAIN living space:\n"
    "- true ONLY if the entire or main living area is on a lower-ground or "
    "basement floor (e.g. every habitable room is labelled 'Lower Ground Floor' "
    "or 'Basement').\n"
    "- false if the main living area is at or above ground level, including "
    "split-level layouts spanning a ground floor and a lower floor, or a house "
    "that merely includes a basement room.\n"
    "- null if the floor level cannot be determined from the plan(s)."
)


DESCRIPTION_PROMPT = (
    "Extract property details from this residential property listing description. "
    "Return a JSON object with these fields:\n"
    "- tenure_type: one of 'LEASEHOLD', 'FREEHOLD', 'SHARE_OF_FREEHOLD', or null\n"
    "- years_remaining_on_lease: integer years remaining, or null\n"
    "- annual_service_charge: yearly amount in GBP (number only, no currency), or null\n"
    "- annual_ground_rent: annual amount in GBP (number only, no currency), or null\n"
    "- council_tax_band: single letter A-I, or null\n"
    "- bedrooms: integer number of bedrooms, or null\n"
    "- bathrooms: integer number of bathrooms, or null\n"
    "- below_ground: true ONLY if the main/entire living area is below street "
    "level (a lower-ground floor flat or basement flat); false if at or above "
    "ground level (including split-level homes spanning ground and a lower "
    "floor, or a house that merely has a basement room); null if not "
    "determinable from the text\n\n"
    "If a field is not mentioned, use null. Extract only information explicitly "
    "stated in the description."
)


def build_floor_plan_request(listing_id: str, images: list[bytes]) -> ExtractionRequest:
    """Build a typed batch request for floor plan extraction across all images."""
    image_blocks: list[dict[str, Any]] = [
        {
            "type": "image",
            "source": {
                "type": "base64",
                "media_type": detect_image_format(image),
                "data": base64.b64encode(image).decode("ascii"),
            },
        }
        for image in images
    ]
    content: list[dict[str, Any]] = [{"type": "text", "text": FLOOR_PLAN_PROMPT}]
    content.extend(image_blocks)
    output_config = cast("OutputConfigParam", build_output_config(FloorPlanExtraction))
    messages = cast("list[MessageParam]", [{"role": "user", "content": content}])
    request: Request = {
        "custom_id": f"fp_{listing_id}",
        "params": {
            "model": MODEL,
            "max_tokens": 1024,
            "output_config": output_config,
            "messages": messages,
        },
    }
    return ExtractionRequest(
        meta=RequestMeta(kind=ExtractionKind.FLOOR_PLAN, listing_id=listing_id),
        request=request,
    )


def build_description_request(listing_id: str, description: str) -> ExtractionRequest:
    """Build a typed batch request for property description extraction."""
    clean = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", description)).strip()
    output_config = cast(
        "OutputConfigParam", build_output_config(ExtractedPropertyInfo)
    )
    messages = cast(
        "list[MessageParam]",
        [{"role": "user", "content": f"{DESCRIPTION_PROMPT}\n\nDescription:\n{clean}"}],
    )
    request: Request = {
        "custom_id": f"desc_{listing_id}",
        "params": {
            "model": MODEL,
            "max_tokens": 256,
            "output_config": output_config,
            "messages": messages,
        },
    }
    return ExtractionRequest(
        meta=RequestMeta(kind=ExtractionKind.DESCRIPTION, listing_id=listing_id),
        request=request,
    )
