from datetime import datetime

from pydantic import BaseModel

__all__ = ["RightmoveProperty", "RightmovePropertyAlert"]


class RightmoveProperty(BaseModel):
    listing_id: str
    url: str
    image_url: str | None
    price_gbp: int | None
    price_text: str
    price_qualifier: str | None
    is_reduced: bool
    property_type: str | None
    address: str | None
    marketed_by: str | None
    agent_phone: str | None
    photo_count: int | None
    floorplan_count: int | None


class RightmovePropertyAlert(BaseModel):
    message_id: str
    subject: str
    received_at: datetime
    properties: list[RightmoveProperty]
    # How many listings the subject announces; None when it does not say.
    # Rightmove shows at most 14 of them, so this can exceed what is shown.
    declared_count: int | None = None
    # Distinct listing IDs linked anywhere in the email, collected without
    # relying on its layout.
    linked_listing_ids: list[str] = []
    # Set when the email could not be read at all, so there is nothing to
    # count; the alert then stands in for the email with no properties.
    parse_error: str | None = None

    @property
    def missing_count(self) -> int:
        """Listings the email links that the parser did not return.

        Non-zero means the parser no longer matches Rightmove's email layout.
        """
        if self.parse_error is not None:
            return 1
        parsed = {prop.listing_id for prop in self.properties}
        missing = len(set(self.linked_listing_ids) - parsed)
        if not missing and not self.properties and self.declared_count:
            # The subject promises listings but none are linked in a form we
            # recognise: the listing URLs themselves have changed.
            return 1
        return missing
