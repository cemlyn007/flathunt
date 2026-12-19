"""Old import path of ``TransportGraph``, kept so that saved graphs still load.

Dagster stores the ``roads``, ``transport`` and ``roads_and_transport`` assets as
pickles, and a pickle finds its class by import path. Those written before the
class moved to ``flathunt.commute.graph`` name this module, and a deployment keeps
reading them until its road or TfL source data next changes. Delete this module
only once the live graphs have been rebuilt. New code must not import it.
"""

from flathunt.commute.graph import TransportGraph

__all__ = ["TransportGraph"]
