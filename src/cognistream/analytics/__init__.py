"""Rule-based analytics modules for CogniStream."""

from cognistream.analytics.base import AnalyticsResult, BaseAnalyzer
from cognistream.analytics.cognitive_load import CognitiveLoadAnalyzer
from cognistream.analytics.data_quality import DataQualityProfiler
from cognistream.analytics.developer_comparison import DeveloperComparisonAnalyzer
from cognistream.analytics.flow_state import FlowStateAnalyzer
from cognistream.analytics.forecasting import ProductivityForecastAnalyzer
from cognistream.analytics.insights import ProductivityInsightsAnalyzer
from cognistream.analytics.period_comparison import PeriodComparisonAnalyzer
from cognistream.analytics.productivity import ProductivityAnalyzer
from cognistream.analytics.quality_recommendations import (
    DataQualityRecommendationAnalyzer,
    generate_quality_recommendations,
)
from cognistream.analytics.work_rhythm import WorkRhythmAnalyzer
from cognistream.analytics.workload_distribution import WorkloadDistributionAnalyzer

__all__ = [
    "AnalyticsResult",
    "BaseAnalyzer",
    "FlowStateAnalyzer",
    "CognitiveLoadAnalyzer",
    "ProductivityAnalyzer",
    "DataQualityProfiler",
    "DataQualityRecommendationAnalyzer",
    "generate_quality_recommendations",
    "DeveloperComparisonAnalyzer",
    "WorkRhythmAnalyzer",
    "WorkloadDistributionAnalyzer",
    "ProductivityForecastAnalyzer",
    "ProductivityInsightsAnalyzer",
    "PeriodComparisonAnalyzer",
]
