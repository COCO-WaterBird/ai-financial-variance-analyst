"""
Materiality Policy Configuration.

Defines materiality thresholds for variance reporting.
Supports different thresholds per account category and company policy.

Materiality can be defined by:
- Absolute dollar amount (e.g., > $50K)
- Percentage of budget (e.g., > 5% of budget)
- Both (must exceed BOTH thresholds)
- Either (must exceed EITHER threshold)
"""

from dataclasses import dataclass, field
from typing import Literal, Optional
from enum import Enum
import json
import os


class ThresholdMode(Enum):
    """How to combine amount and percentage thresholds."""
    BOTH = "both"           # Must exceed both amount AND percentage
    EITHER = "either"       # Must exceed amount OR percentage
    AMOUNT_ONLY = "amount"  # Only amount threshold matters
    PERCENTAGE_ONLY = "pct" # Only percentage threshold matters


@dataclass
class MaterialityThreshold:
    """
    Defines materiality criteria for a category of accounts.

    A variance is "material" and will be flagged/explained if it meets
    the threshold criteria defined here.
    """
    # Threshold values
    amount_threshold: float = 50_000.0      # $50K default
    percentage_threshold: float = 5.0        # 5% default

    # How to combine thresholds
    mode: ThresholdMode = ThresholdMode.BOTH

    # Category this applies to (None = default for all)
    category: Optional[str] = None

    # Human-readable description
    description: str = "Default materiality threshold"

    def is_material(self, budget: float, variance_amount: float) -> bool:
        """
        Determine if a variance is material based on this threshold.

        Args:
            budget: The budgeted amount
            variance_amount: The variance amount (actual - budget)

        Returns:
            True if variance is material, False otherwise
        """
        abs_variance = abs(variance_amount)
        abs_pct = abs(variance_amount / budget * 100) if budget != 0 else 0.0

        exceeds_amount = abs_variance >= self.amount_threshold
        exceeds_pct = abs_pct >= self.percentage_threshold

        match self.mode:
            case ThresholdMode.BOTH:
                return exceeds_amount and exceeds_pct
            case ThresholdMode.EITHER:
                return exceeds_amount or exceeds_pct
            case ThresholdMode.AMOUNT_ONLY:
                return exceeds_amount
            case ThresholdMode.PERCENTAGE_ONLY:
                return exceeds_pct

    def get_explanation(self, budget: float, variance_amount: float) -> str:
        """Get human-readable explanation of why this variance is/isn't material."""
        abs_variance = abs(variance_amount)
        abs_pct = abs(variance_amount / budget * 100) if budget != 0 else 0.0

        status = "MATERIAL" if self.is_material(budget, variance_amount) else "IMMATERIAL"

        match self.mode:
            case ThresholdMode.BOTH:
                return f"[{status}] Amount ${abs_variance:,.0f} {'>' if abs_variance >= self.amount_threshold else '<'} ${self.amount_threshold:,.0f} AND {abs_pct:.1f}% {'>' if abs_pct >= self.percentage_threshold else '<'} {self.percentage_threshold:.1f}%"
            case ThresholdMode.EITHER:
                return f"[{status}] Amount ${abs_variance:,.0f} OR {abs_pct:.1f}% exceeds threshold"
            case ThresholdMode.AMOUNT_ONLY:
                return f"[{status}] Amount ${abs_variance:,.0f} {'>' if abs_variance >= self.amount_threshold else '<'} ${self.amount_threshold:,.0f}"
            case ThresholdMode.PERCENTAGE_ONLY:
                return f"[{status}] {abs_pct:.1f}% {'>' if abs_pct >= self.percentage_threshold else '<'} {self.percentage_threshold:.1f}%"


@dataclass
class MaterialityPolicy:
    """
    Complete materiality policy for an organization.

    Contains default threshold and category-specific overrides.
    """
    # Default threshold for accounts without a specific category
    default: MaterialityThreshold = field(
        default_factory=lambda: MaterialityThreshold(
            amount_threshold=50_000.0,
            percentage_threshold=5.0,
            mode=ThresholdMode.BOTH,
            description="Default: >$50K AND >5% of budget"
        )
    )

    # Category-specific thresholds
    # Key: category name (e.g., "materials", "labor", "overhead")
    # Value: threshold configuration
    category_thresholds: dict[str, MaterialityThreshold] = field(default_factory=dict)

    # Minimum count of material items to trigger detailed analysis
    min_items_for_analysis: int = 3

    # Maximum items to analyze in detail
    max_items_for_analysis: int = 20

    def get_threshold_for_account(self, account_name: str) -> MaterialityThreshold:
        """
        Get the appropriate threshold for an account based on its category.

        Args:
            account_name: Name of the account to check

        Returns:
            MaterialityThreshold to use for this account
        """
        account_lower = account_name.lower()

        # Check each category in order of specificity
        for category, threshold in self.category_thresholds.items():
            category_lower = category.lower()

            # Check if account contains the category keyword
            # e.g., "Raw Materials - Battery" contains "materials"
            if category_lower in account_lower:
                return threshold

        return self.default

    def filter_material_variances(
        self,
        variance_df,  # pandas DataFrame
    ) -> tuple:
        """
        Filter variances based on materiality policy.

        Args:
            variance_df: DataFrame with Budget, Actual, Account Name columns

        Returns:
            Tuple of (material_df, immaterial_df, filter_summary)
        """
        material_items = []
        immaterial_items = []
        filter_log = []

        for idx, row in variance_df.iterrows():
            account = row.get("Account Name", "")
            budget = float(row.get("Budget", 0) or 0)
            actual = float(row.get("Actual", 0) or 0)
            variance_amount = actual - budget

            threshold = self.get_threshold_for_account(account)
            is_material = threshold.is_material(budget, variance_amount)
            explanation = threshold.get_explanation(budget, variance_amount)

            item = {
                **row.to_dict(),
                "threshold_applied": f"{threshold.mode.value}: ${threshold.amount_threshold:,.0f}, {threshold.percentage_threshold:.1f}%",
                "materiality_check": explanation,
                "is_material": is_material,
            }

            if is_material:
                material_items.append(item)
            else:
                immaterial_items.append(item)

            filter_log.append({
                "account": account,
                "variance": variance_amount,
                "explanation": explanation,
                "material": is_material,
            })

        import pandas as pd
        material_df = pd.DataFrame(material_items) if material_items else pd.DataFrame()
        immaterial_df = pd.DataFrame(immaterial_items) if immaterial_items else pd.DataFrame()

        summary = {
            "total_variances": len(variance_df),
            "material_count": len(material_items),
            "immaterial_count": len(immaterial_items),
            "filter_logic": f"Mode: {self.default.mode.value}, Amount: ${self.default.amount_threshold:,.0f}, Pct: {self.default.percentage_threshold:.1f}%",
        }

        return material_df, immaterial_df, summary, filter_log

    @classmethod
    def from_config(cls, config_path: str) -> "MaterialityPolicy":
        """Load policy from JSON configuration file."""
        with open(config_path, 'r') as f:
            config = json.load(f)

        return cls.from_dict(config)

    def to_config(self, config_path: str) -> None:
        """Save policy to JSON configuration file."""
        config = self.to_dict()
        with open(config_path, 'w') as f:
            json.dump(config, f, indent=2)

    @classmethod
    def from_dict(cls, data: dict) -> "MaterialityPolicy":
        """Create policy from dictionary."""
        default_data = data.get("default", {})
        default = MaterialityThreshold(
            amount_threshold=default_data.get("amount_threshold", 50_000.0),
            percentage_threshold=default_data.get("percentage_threshold", 5.0),
            mode=ThresholdMode(default_data.get("mode", "both")),
            description=default_data.get("description", "Default"),
        )

        category_thresholds = {}
        for cat, cat_data in data.get("category_thresholds", {}).items():
            category_thresholds[cat] = MaterialityThreshold(
                amount_threshold=cat_data.get("amount_threshold", 50_000.0),
                percentage_threshold=cat_data.get("percentage_threshold", 5.0),
                mode=ThresholdMode(cat_data.get("mode", "both")),
                description=cat_data.get("description", cat),
                category=cat,
            )

        return cls(
            default=default,
            category_thresholds=category_thresholds,
            min_items_for_analysis=data.get("min_items_for_analysis", 3),
            max_items_for_analysis=data.get("max_items_for_analysis", 20),
        )

    def to_dict(self) -> dict:
        """Convert policy to dictionary."""
        return {
            "default": {
                "amount_threshold": self.default.amount_threshold,
                "percentage_threshold": self.default.percentage_threshold,
                "mode": self.default.mode.value,
                "description": self.default.description,
            },
            "category_thresholds": {
                cat: {
                    "amount_threshold": t.amount_threshold,
                    "percentage_threshold": t.percentage_threshold,
                    "mode": t.mode.value,
                    "description": t.description,
                }
                for cat, t in self.category_thresholds.items()
            },
            "min_items_for_analysis": self.min_items_for_analysis,
            "max_items_for_analysis": self.max_items_for_analysis,
        }


# =============================================================================
# Default Policy Configurations
# =============================================================================

DEFAULT_POLICY = MaterialityPolicy()

# Example: Manufacturing company with category-specific thresholds
MANUFACTURING_POLICY = MaterialityPolicy(
    default=MaterialityThreshold(
        amount_threshold=25_000.0,
        percentage_threshold=3.0,
        mode=ThresholdMode.BOTH,
        description="Standard: >$25K AND >3% of budget",
    ),
    category_thresholds={
        "materials": MaterialityThreshold(
            amount_threshold=50_000.0,
            percentage_threshold=5.0,
            mode=ThresholdMode.BOTH,
            description="Materials: >$50K AND >5% of budget",
            category="materials",
        ),
        "labor": MaterialityThreshold(
            amount_threshold=30_000.0,
            percentage_threshold=4.0,
            mode=ThresholdMode.BOTH,
            description="Labor: >$30K AND >4% of budget",
            category="labor",
        ),
        "overhead": MaterialityThreshold(
            amount_threshold=15_000.0,
            percentage_threshold=10.0,
            mode=ThresholdMode.PERCENTAGE_ONLY,
            description="Overhead: >10% of budget (lower absolute threshold)",
            category="overhead",
        ),
        "capex": MaterialityThreshold(
            amount_threshold=100_000.0,
            percentage_threshold=2.0,
            mode=ThresholdMode.EITHER,
            description="CapEx: >$100K OR >2% of budget",
            category="capex",
        ),
    },
)

# Example: Service company with different priorities
SERVICE_POLICY = MaterialityPolicy(
    default=MaterialityThreshold(
        amount_threshold=10_000.0,
        percentage_threshold=8.0,
        mode=ThresholdMode.EITHER,
        description="Service: >$10K OR >8% of budget",
    ),
    category_thresholds={
        "labor": MaterialityThreshold(
            amount_threshold=20_000.0,
            percentage_threshold=5.0,
            mode=ThresholdMode.BOTH,
            description="Labor: >$20K AND >5% of budget",
            category="labor",
        ),
        "travel": MaterialityThreshold(
            amount_threshold=5_000.0,
            percentage_threshold=15.0,
            mode=ThresholdMode.EITHER,
            description="Travel: Lower threshold - often volatile",
            category="travel",
        ),
    },
)


def get_policy(policy_name: str = "default") -> MaterialityPolicy:
    """
    Get a pre-defined policy by name.

    Args:
        policy_name: "default", "manufacturing", or "service"

    Returns:
        MaterialityPolicy instance
    """
    policies = {
        "default": DEFAULT_POLICY,
        "manufacturing": MANUFACTURING_POLICY,
        "service": SERVICE_POLICY,
    }

    # Also check for environment variable config path
    config_path = os.environ.get("MATERIALITY_CONFIG")
    if config_path and os.path.exists(config_path):
        return MaterialityPolicy.from_config(config_path)

    return policies.get(policy_name, DEFAULT_POLICY)
