import os
from collections.abc import Iterator
from pathlib import Path

import dagster as dg
import yaml

from flathunt.defs.network import (
    isochrone_intersection,
    monitor_roads_shapefile,
    monitor_tfl_topology,
    roads,
    roads_and_transport,
    roads_shapefile,
    tfl_network_topology,
    transport,
)
from flathunt.defs.paths import REPO_ROOT
from flathunt.defs.resources import (
    CacheResource,
    ImapResource,
    QueriesResource,
    SearchCriteriaResource,
    SmtpResource,
    TflResource,
    ZooplaResource,
)
from flathunt.defs.rightmove_email import rightmove_email_pipeline
from flathunt.defs.rightmove_search import (
    candidate_properties,
    extracted_attributes,
    matched_properties,
    matched_property_ids,
    notified_properties,
    rightmove_property_details,
)
from flathunt.defs.zoopla import zoopla_pipeline

_resources_cfg = yaml.safe_load((REPO_ROOT / "resources.yaml").read_text())

# One entry per site that sends alert emails.
alert_pipelines = [zoopla_pipeline, rightmove_email_pipeline]

all_assets = [
    roads_shapefile,
    tfl_network_topology,
    roads,
    transport,
    roads_and_transport,
    isochrone_intersection,
    candidate_properties,
    matched_property_ids,
    rightmove_property_details,
    extracted_attributes,
    matched_properties,
    notified_properties,
    *(asset for pipeline in alert_pipelines for asset in pipeline.assets),
]

all_resources = {
    "tfl_resource": TflResource(),
    "cache": CacheResource(**_resources_cfg["cache"]),
    "queries": QueriesResource(**_resources_cfg["queries"]),
    "smtp": SmtpResource(**_resources_cfg["smtp"]),
    "imap": ImapResource(),
    "search_criteria": SearchCriteriaResource(**_resources_cfg["search_criteria"]),
    # Optional block: the stock timeouts are fine on x86, so only slow hardware
    # needs to write a `zoopla:` key into its resources.yaml.
    "zoopla": ZooplaResource(**_resources_cfg.get("zoopla", {})),
    "fs_io_manager": dg.FilesystemIOManager(
        base_dir=str(Path(_resources_cfg["cache"]["data_dir"]) / "dagster_io")
    ),
}

# Every check emails the owner when it fails (see flathunt.defs.guards): a site
# changing its emails or pages must not go unnoticed again.
all_asset_checks = [check for pipeline in alert_pipelines for check in pipeline.checks]

all_sensors = [
    monitor_roads_shapefile,
    monitor_tfl_topology,
    *(pipeline.sensor for pipeline in alert_pipelines),
]

# The email-alert jobs run dozens of times a day and each step does a few seconds
# of work. Dagster's default multiprocess executor starts a fresh interpreter per
# step, and every one of them re-imports this module -- about 9.5s of CPU on the
# Pi, several times the cost of the steps themselves. Running the steps inside
# the run process pays for that import once. The steps depend on one another almost
# in a straight line, so nothing is lost by not running them in parallel.
alert_jobs = [
    dg.define_asset_job(
        name=pipeline.source.pipeline,
        executor_def=dg.in_process_executor,
        selection=dg.AssetSelection.assets(*pipeline.assets),
    )
    for pipeline in alert_pipelines
]

rightmove_search_job = dg.define_asset_job(
    name="rightmove_search",
    selection=dg.AssetSelection.assets(
        "candidate_properties",
        "matched_property_ids",
        "rightmove_property_details",
        "extracted_attributes",
        "matched_properties",
        "notified_properties",
    ),
)

all_jobs = [*alert_jobs, rightmove_search_job]

_DAILY_CRON = os.environ.get("FLATHUNT__DAILY_CRON", "0 22 * * *")

flathunt_job = dg.define_asset_job(
    name="flathunt",
    selection=dg.AssetSelection.groups(
        "network_data",
        "rightmove_search",
        *(pipeline.source.pipeline for pipeline in alert_pipelines),
        "notification",
    ),
)

flathunt_schedule = dg.ScheduleDefinition(
    job=flathunt_job,
    cron_schedule=_DAILY_CRON,
)


# Both sensors below only react to the network graph being rebuilt, which happens
# when the road or TfL source data changes -- and the sensors watching for that
# tick every 15 minutes. Dagster's default 30-second interval made these two
# responsible for most of the daemon's idle CPU on the Pi while noticing nothing
# sooner in practice, so they tick at the same pace as their sources.
_GRAPH_SENSOR_INTERVAL = 900  # seconds


@dg.asset_sensor(
    asset_key=dg.AssetKey("roads_and_transport"),
    job=flathunt_job,
    default_status=dg.DefaultSensorStatus.RUNNING,
    minimum_interval_seconds=_GRAPH_SENSOR_INTERVAL,
)
def flathunt_on_graph_update(
    context: dg.SensorEvaluationContext,
    asset_event: dg.EventLogEntry,
) -> Iterator[dg.RunRequest | dg.SkipReason]:
    active = context.instance.get_runs(
        filters=dg.RunsFilter(
            job_name="flathunt",
            statuses=[
                dg.DagsterRunStatus.QUEUED,
                dg.DagsterRunStatus.STARTING,
                dg.DagsterRunStatus.STARTED,
            ],
        )
    )
    if active:
        yield dg.SkipReason(
            f"flathunt already has {len(active)} active run(s); skipping."
        )
        return
    yield dg.RunRequest(run_key=asset_event.run_id)


defs = dg.Definitions(
    assets=all_assets,
    asset_checks=all_asset_checks,
    resources=all_resources,
    jobs=[flathunt_job, *all_jobs],
    schedules=[flathunt_schedule],
    sensors=[
        *all_sensors,
        dg.AutomationConditionSensorDefinition(
            name="flathunt_automation_sensor",
            target=dg.AssetSelection.assets(roads, transport, roads_and_transport),
            default_status=dg.DefaultSensorStatus.RUNNING,
            minimum_interval_seconds=_GRAPH_SENSOR_INTERVAL,
        ),
        flathunt_on_graph_update,
    ],
)
