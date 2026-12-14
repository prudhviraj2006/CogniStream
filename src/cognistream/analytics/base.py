"""Shared interfaces and result structures for CogniStream analytics modules."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Sequence

from cognistream.data.models import ActivityRecord


@dataclass(frozen=True)
class AnalyticsResult:
    """Standardized output container returned by all analyzer modules."""

    analyzer: str
    status: str
    record_count: int
    metrics: dict[str, Any] = field(default_factory=dict)
    notes: str = ""


class BaseAnalyzer(ABC):
    """Abstract base class for reusable developer analytics modules."""

    name: str = "base_analyzer"

    @abstractmethod
    def analyze(self, records: Sequence[ActivityRecord]) -> AnalyticsResult:
        """Analyze normalized developer activity records and return structured metrics."""
