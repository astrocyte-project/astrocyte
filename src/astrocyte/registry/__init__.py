"""The registry: what a deployment runs, and what is known about applications.

One entry per service (ADR-018), and a catalog it may lean on (ADR-019).
"""

from astrocyte.registry.apps import App, catalog
from astrocyte.registry.entries import (
    Deployment,
    Service,
    load_deployment,
    parse_deployment,
)
from astrocyte.registry.parts import DeploymentError

__all__ = [
    "App",
    "Deployment",
    "DeploymentError",
    "Service",
    "catalog",
    "load_deployment",
    "parse_deployment",
]
