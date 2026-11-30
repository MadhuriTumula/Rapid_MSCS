"""Project-specific errors.

Library code raises these instead of returning partial or invented results.
"""


class ProjectError(Exception):
    """Base error for the research package."""


class ProjectRootError(ProjectError):
    """The project root could not be located."""


class ConfigurationError(ProjectError):
    """A configuration file is missing, mistyped, or internally inconsistent."""


class ProvenanceError(ProjectError):
    """A provenance record is incomplete or contradicts the file on disk.

    Reserved for later phases that record downloads and transformations.
    """
