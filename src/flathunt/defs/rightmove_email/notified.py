import dagster as dg

from flathunt.defs.notification.stage import notify_new_properties
from flathunt.defs.resources import CacheResource, SmtpResource
from flathunt.listings.model import Listing

__all__ = ["rightmove_notified_properties"]


@dg.asset(group_name="notification")
def rightmove_notified_properties(
    context: dg.AssetExecutionContext,
    cache: CacheResource,
    smtp: SmtpResource,
    rightmove_email_matched_properties: list[Listing],
) -> None:
    notify_new_properties(
        context,
        properties=rightmove_email_matched_properties,
        cache=cache,
        smtp=smtp,
        subject_prefix="Flathunt (Rightmove)",
        label="Rightmove email",
    )
