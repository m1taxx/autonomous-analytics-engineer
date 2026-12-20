"""Public API for deterministic product analytics and A/B metrics."""

from aae.analytics.ab import (
    adjust_p_values,
    check_srm,
    evaluate_ab_experiment,
    mann_whitney_u_test,
    two_proportion_z_test,
)
from aae.analytics.autonomous import (
    AnomalyFinding,
    AutonomousAnalysisReport,
    CorrelationFinding,
    DataQualityFinding,
    RecommendedTest,
    compute_numeric_correlations,
    detect_anomalies,
    run_autonomous_eda,
    select_statistical_tests,
)
from aae.analytics.inputs import (
    load_analytics_table,
    table_from_mappings,
    table_from_query_result,
)
from aae.analytics.models import (
    ABExperimentReport,
    AnalyticsTable,
    CohortRetention,
    GroupCount,
    MannWhitneyResult,
    MultipleTestingMethod,
    ProportionTestResult,
    RetentionReport,
    RetentionWindow,
    SRMResult,
    SRMStatus,
)
from aae.analytics.retention import (
    compute_cohort_retention,
    compute_retention_from_flags,
)

__all__ = [
    "ABExperimentReport",
    "AnalyticsTable",
    "AnomalyFinding",
    "AutonomousAnalysisReport",
    "CohortRetention",
    "CorrelationFinding",
    "DataQualityFinding",
    "GroupCount",
    "MannWhitneyResult",
    "MultipleTestingMethod",
    "ProportionTestResult",
    "RecommendedTest",
    "RetentionReport",
    "RetentionWindow",
    "SRMResult",
    "SRMStatus",
    "adjust_p_values",
    "check_srm",
    "compute_cohort_retention",
    "compute_numeric_correlations",
    "compute_retention_from_flags",
    "detect_anomalies",
    "evaluate_ab_experiment",
    "load_analytics_table",
    "mann_whitney_u_test",
    "run_autonomous_eda",
    "select_statistical_tests",
    "table_from_mappings",
    "table_from_query_result",
    "two_proportion_z_test",
]
