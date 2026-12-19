import dagster as dg

from flathunt.defs.notification.stage import notify_new_properties
from flathunt.defs.resources import CacheResource, SmtpResource
from flathunt.models import FinalProperty

__all__ = ["zoopla_notified_properties"]


@dg.asset(group_name="notification")
def zoopla_notified_properties(
    context: dg.AssetExecutionContext,
    cache: CacheResource,
    smtp: SmtpResource,
    zoopla_matched_properties: list[FinalProperty],
) -> None:
    notify_new_properties(
        context,
        properties=zoopla_matched_properties,
        cache=cache,
        smtp=smtp,
        subject_prefix="Flathunt (Zoopla)",
        label="Zoopla",
    )
