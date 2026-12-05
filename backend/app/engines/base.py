"""Shared base protocol for ClarifyFlow's four isolated AI engines."""

from typing import Protocol, TypeVar, runtime_checkable

InputT = TypeVar("InputT", contravariant=True)
OutputT = TypeVar("OutputT", covariant=True)


@runtime_checkable
class BaseEngine(Protocol[InputT, OutputT]):
    """Common contract for an isolated backend processing engine."""

    name: str

    async def run(self, payload: InputT) -> OutputT:
        """Process typed input and return typed output without side effects."""
        ...
