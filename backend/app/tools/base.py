"""What a tool must provide. Adding a tool means one module here and one registry entry."""

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from pydantic import BaseModel, ConfigDict

# The sandbox process reports its outcome in this file, next to the output.
RESULT_NAME = "result.json"


class ToolParameters(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)


@dataclass(frozen=True)
class ToolLimits:
    max_pdf_pages: int


class ToolError(Exception):
    """The file or parameters cannot be processed. Retrying would not help.

    The code must be listed in app.services.failures.
    """

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class Tool:
    id: str
    parameters: type[ToolParameters]
    input_types: frozenset[str]
    # A key of app.files.validation.FILE_TYPES, which also defines the output's signature.
    output_type: str
    output_suffix: str
    # Reads the first path and writes the second, which exists and is empty. It cannot create other
    # files, start processes or use the network. Runs in the worker's sandbox process, so import
    # heavy libraries inside the function: the API imports this module too.
    process: Callable[[Path, Path, ToolParameters, ToolLimits], None]
