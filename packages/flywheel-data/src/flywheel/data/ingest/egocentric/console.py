"""What the egocentric commands share: how one refuses, and how it speaks."""

from __future__ import annotations

import sys
from collections.abc import Iterator
from contextlib import contextmanager

import typer
from flywheel.data.api import ConfigError


@contextmanager
def refusals() -> Iterator[None]:
    """A refusal of a command: one line on stderr, exit 2. The gate's DeidBlocked and
    ConfigError are ValueErrors; a model that does not answer raises URLError, an OSError,
    and the step has written nothing (files.py)."""
    try:
        yield
    except (ConfigError, ValueError, OSError) as error:
        typer.echo(str(error), err=True)
        sys.exit(2)


def say(text: str) -> None:
    typer.echo(text)
