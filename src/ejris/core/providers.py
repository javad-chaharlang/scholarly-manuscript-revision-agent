"""Provider-neutral execution port. Authorization belongs to the caller."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Protocol, runtime_checkable


@dataclass(frozen=True, slots=True)
class ProviderCapabilities:
    provider_id: str
    version: str | None
    external: bool
    ready: bool
    message: str
    failure_code: str | None = None
    executable: str | None = None
    supports_jsonl: bool = False
    supports_output_schema: bool = False
    supports_output_last_message: bool = False

    @property
    def structured_mode(self) -> str:
        if self.supports_jsonl:
            return 'OUTPUT_SCHEMA_JSONL' if self.supports_output_schema else 'JSONL_FINAL_OBJECT'
        return 'FINAL_JSON'


@dataclass(frozen=True, slots=True)
class ProviderResult:
    exit_code: int
    stdout: str
    stderr: str
    duration_seconds: float
    timed_out: bool = False
    cancelled: bool = False
    process_id: int | None = None


class ProviderError(RuntimeError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


@runtime_checkable
class ModelProvider(Protocol):
    """Trusted adapter port; not a sandbox or permission grant."""

    def health(self) -> ProviderCapabilities: ...

    def execute(self, *, prompt: str, working_directory: Path,
                output_schema_path: Path, output_last_message_path: Path | None,
                cancellation_requested: Callable[[], bool]) -> ProviderResult: ...

    def failure_code(self, result: ProviderResult) -> str: ...


class MockProvider:
    """Explicit deterministic test double. No network, subprocess or file writes."""

    def __init__(self, response: str, *, exit_code: int = 0, timed_out: bool = False):
        self._response = response
        self._exit_code = exit_code
        self._timed_out = timed_out
        self.calls = 0

    def health(self) -> ProviderCapabilities:
        return ProviderCapabilities('mock', '1.0.0', False, True, 'Synthetic fixture only.')

    def execute(self, *, prompt: str, working_directory: Path,
                output_schema_path: Path, output_last_message_path: Path | None,
                cancellation_requested: Callable[[], bool]) -> ProviderResult:
        self.calls += 1
        if cancellation_requested():
            return ProviderResult(2, '', '', 0.0, cancelled=True)
        return ProviderResult(self._exit_code, self._response, '', 0.0,
                              timed_out=self._timed_out)

    def failure_code(self, result: ProviderResult) -> str:
        if result.cancelled:
            return 'USER_CANCELLED'
        if result.timed_out:
            return 'TASK_TIMEOUT'
        return 'MOCK_EXIT_NONZERO'
