"""
Chart of Accounts Mapping System.

Maps accounts between different source systems (GL) and budget structures.
Handles common mismatches:
- Different naming conventions (e.g., "6100-Mfg Overhead" vs "Manufacturing Overhead")
- Different granularity levels (e.g., multiple GL accounts map to one budget line)
- Account hierarchy differences

All mappings are explicit and configurable, not guessed by AI.
"""

from dataclasses import dataclass, field
from typing import Literal, Optional
import json
import re
from enum import Enum


class MappingStatus(Enum):
    """Status of an account mapping."""
    MAPPED = "mapped"              # Explicit mapping exists
    FUZZY_MATCH = "fuzzy_match"   # Auto-matched with confidence
    UNMAPPED = "unmapped"         # No mapping found
    AMBIGUOUS = "ambiguous"       # Multiple possible mappings


@dataclass
class AccountMapping:
    """
    Defines a mapping from a source account to a target account.

    Supports:
    - Exact match (account name/number matches exactly)
    - Pattern match (regex pattern)
    - One-to-one (1 GL -> 1 Budget)
    - Many-to-one (N GL -> 1 Budget) - uses group mapping
    """
    # Source account identifier (from GL)
    source_account: str

    # Target account identifier (in budget)
    target_account: str

    # Mapping type
    match_type: Literal["exact", "pattern", "alias"] = "exact"

    # Optional regex pattern (for pattern matching)
    pattern: Optional[str] = None

    # Mapping confidence (0.0 - 1.0)
    confidence: float = 1.0

    # Notes for audit trail
    notes: str = ""

    def matches(self, account_name: str) -> bool:
        """Check if an account name matches this mapping."""
        if self.match_type == "exact":
            return account_name == self.source_account

        elif self.match_type == "pattern" and self.pattern:
            return bool(re.search(self.pattern, account_name, re.IGNORECASE))

        elif self.match_type == "alias":
            # Check if source_account is a substring (case-insensitive)
            return self.source_account.lower() in account_name.lower()

        return False


@dataclass
class MappingGroup:
    """
    Groups multiple source accounts that map to one target account.
    Used for many-to-one mappings (aggregation).
    """
    target_account: str
    source_accounts: list[str]
    notes: str = ""

    def __post_init__(self):
        """Ensure source_accounts is a list."""
        if isinstance(self.source_accounts, str):
            self.source_accounts = [self.source_accounts]


@dataclass
class MappingReport:
    """Report of mapping results."""
    # Statistics
    total_source_accounts: int
    mapped_count: int
    fuzzy_match_count: int
    unmapped_count: int
    ambiguous_count: int

    # Mapping results
    mappings: list[dict]
    unmapped_accounts: list[dict]
    ambiguous_accounts: list[dict]

    # Target account coverage
    target_accounts_found: list[str]
    target_accounts_missing: list[str]  # In target but not in source

    def get_summary(self) -> str:
        """Get human-readable summary."""
        total = self.total_source_accounts
        mapped_pct = (self.mapped_count / total * 100) if total > 0 else 0

        lines = [
            f"Mapping Report:",
            f"  Total accounts: {total}",
            f"  Mapped: {self.mapped_count} ({mapped_pct:.1f}%)",
            f"  Fuzzy match: {self.fuzzy_match_count}",
            f"  Unmapped: {self.unmapped_count}",
            f"  Ambiguous: {self.ambiguous_count}",
            f"  Target accounts found: {len(self.target_accounts_found)}",
        ]

        if self.unmapped_count > 0:
            lines.append(f"\n  WARNING: {self.unmapped_count} accounts have no mapping!")
            lines.append(f"  Examples: {[a['account'] for a in self.unmapped_accounts[:5]]}")

        return "\n".join(lines)


class AccountMapper:
    """
    Maps accounts from source (GL) to target (Budget) structure.

    Usage:
        mapper = AccountMapper.from_config("configs/account_mapping.json")
        report = mapper.map_accounts(source_accounts, target_accounts)
    """

    def __init__(
        self,
        mappings: list[AccountMapping] = None,
        groups: list[MappingGroup] = None,
        case_sensitive: bool = False,
    ):
        """
        Initialize mapper.

        Args:
            mappings: List of explicit account mappings
            groups: List of many-to-one mapping groups
            case_sensitive: Whether to use case-sensitive matching
        """
        self.mappings = mappings or []
        self.groups = groups or []
        self.case_sensitive = case_sensitive

        # Build lookup indexes for performance
        self._build_indexes()

    def _build_indexes(self):
        """Build lookup indexes from mappings and groups."""
        # Exact match index: target_account -> AccountMapping
        self._exact_index: dict[str, AccountMapping] = {}
        # Pattern index: list of (pattern, AccountMapping)
        self._pattern_mappings: list[tuple[re.Pattern, AccountMapping]] = []
        # Alias index: source_account (lowercase) -> AccountMapping
        self._alias_index: dict[str, AccountMapping] = {}
        # Group index: source_account -> target_account
        self._group_index: dict[str, str] = {}

        for mapping in self.mappings:
            if mapping.match_type == "exact":
                key = mapping.source_account if self.case_sensitive else mapping.source_account.lower()
                self._exact_index[key] = mapping
            elif mapping.match_type == "pattern":
                compiled = re.compile(mapping.pattern or "", re.IGNORECASE)
                self._pattern_mappings.append((compiled, mapping))
            elif mapping.match_type == "alias":
                key = mapping.source_account.lower()
                self._alias_index[key] = mapping

        for group in self.groups:
            for source in group.source_accounts:
                key = source if self.case_sensitive else source.lower()
                self._group_index[key] = group.target_account

    def map_account(self, account_name: str) -> tuple[Optional[str], MappingStatus, float]:
        """
        Map a single account to target.

        Priority: exact > alias > pattern > group

        Returns:
            Tuple of (target_account, status, confidence)
        """
        key = account_name if self.case_sensitive else account_name.lower()

        # 1. Check exact matches first
        if key in self._exact_index:
            mapping = self._exact_index[key]
            return mapping.target_account, MappingStatus.MAPPED, mapping.confidence

        # 2. Check alias matches (substring match)
        # Alias: check if source_account is contained in account_name
        for source_key, mapping in self._alias_index.items():
            if source_key in key:  # source is substring of account_name
                return mapping.target_account, MappingStatus.MAPPED, mapping.confidence * 0.9

        # 3. Check pattern matches
        pattern_matches = []
        for pattern, mapping in self._pattern_mappings:
            if pattern.search(account_name):
                pattern_matches.append(mapping)

        if len(pattern_matches) == 1:
            mapping = pattern_matches[0]
            return mapping.target_account, MappingStatus.MAPPED, mapping.confidence * 0.8

        if len(pattern_matches) > 1:
            # Ambiguous - multiple pattern matches
            return None, MappingStatus.AMBIGUOUS, 0.0

        # 4. Check group mappings last (many-to-one)
        if key in self._group_index:
            return self._group_index[key], MappingStatus.MAPPED, 1.0

        return None, MappingStatus.UNMAPPED, 0.0

    def map_accounts(
        self,
        source_accounts: list[str],
        target_accounts: list[str] = None,
    ) -> MappingReport:
        """
        Map all source accounts and generate a report.

        Args:
            source_accounts: List of account names from source (GL)
            target_accounts: Optional list of expected target accounts (for validation)

        Returns:
            MappingReport with results and statistics
        """
        mappings = []
        unmapped = []
        ambiguous = []

        target_found = set()

        for account in source_accounts:
            target, status, confidence = self.map_account(account)

            result = {
                "account": account,
                "target_account": target,
                "status": status.value,
                "confidence": confidence,
            }

            if status == MappingStatus.MAPPED:
                mappings.append(result)
                target_found.add(target)
            elif status == MappingStatus.UNMAPPED:
                unmapped.append(result)
            elif status == MappingStatus.AMBIGUOUS:
                ambiguous.append(result)

        # Calculate statistics
        total = len(source_accounts)
        mapped_count = len(mappings)
        fuzzy_count = sum(1 for m in mappings if m["confidence"] < 1.0)

        # Find target accounts not covered by source
        target_missing = []
        if target_accounts:
            target_missing = [t for t in target_accounts if t not in target_found]

        return MappingReport(
            total_source_accounts=total,
            mapped_count=mapped_count,
            fuzzy_match_count=fuzzy_count,
            unmapped_count=len(unmapped),
            ambiguous_count=len(ambiguous),
            mappings=mappings,
            unmapped_accounts=unmapped,
            ambiguous_accounts=ambiguous,
            target_accounts_found=list(target_found),
            target_accounts_missing=target_missing,
        )

    def add_mapping(self, mapping: AccountMapping):
        """Add a new mapping at runtime."""
        self.mappings.append(mapping)
        self._build_indexes()

    def remove_mapping(self, source_account: str):
        """Remove a mapping by source account."""
        self.mappings = [m for m in self.mappings if m.source_account != source_account]
        self._build_indexes()

    @classmethod
    def from_config(cls, config_path: str) -> "AccountMapper":
        """Load mapper from JSON configuration file."""
        with open(config_path, 'r') as f:
            config = json.load(f)

        mappings = []
        for m in config.get("mappings", []):
            mappings.append(AccountMapping(
                source_account=m["source_account"],
                target_account=m["target_account"],
                match_type=m.get("match_type", "exact"),
                pattern=m.get("pattern"),
                confidence=m.get("confidence", 1.0),
                notes=m.get("notes", ""),
            ))

        groups = []
        for g in config.get("groups", []):
            groups.append(MappingGroup(
                target_account=g["target_account"],
                source_accounts=g["source_accounts"],
                notes=g.get("notes", ""),
            ))

        return cls(
            mappings=mappings,
            groups=groups,
            case_sensitive=config.get("case_sensitive", False),
        )

    def to_config(self, config_path: str) -> None:
        """Save mapper configuration to JSON file."""
        config = {
            "case_sensitive": self.case_sensitive,
            "mappings": [
                {
                    "source_account": m.source_account,
                    "target_account": m.target_account,
                    "match_type": m.match_type,
                    "pattern": m.pattern,
                    "confidence": m.confidence,
                    "notes": m.notes,
                }
                for m in self.mappings
            ],
            "groups": [
                {
                    "target_account": g.target_account,
                    "source_accounts": g.source_accounts,
                    "notes": g.notes,
                }
                for g in self.groups
            ],
        }

        with open(config_path, 'w') as f:
            json.dump(config, f, indent=2)

    def validate(self, source_accounts: list[str], target_accounts: list[str]) -> dict:
        """
        Validate mapping coverage and return validation report.

        Args:
            source_accounts: Accounts from source system
            target_accounts: Accounts in target/budget system

        Returns:
            Validation report with issues and recommendations
        """
        report = self.map_accounts(source_accounts, target_accounts)

        issues = []
        recommendations = []

        # Check unmapped accounts
        if report.unmapped_count > 0:
            issues.append({
                "type": "unmapped_accounts",
                "count": report.unmapped_count,
                "severity": "HIGH",
                "accounts": [a["account"] for a in report.unmapped_accounts[:10]],
            })
            recommendations.append(
                "Add explicit mappings for unmapped accounts in the configuration file"
            )

        # Check ambiguous accounts
        if report.ambiguous_count > 0:
            issues.append({
                "type": "ambiguous_mappings",
                "count": report.ambiguous_count,
                "severity": "HIGH",
                "accounts": [a["account"] for a in report.ambiguous_accounts[:10]],
            })
            recommendations.append(
                "Review pattern matches - multiple patterns may be matching the same account"
            )

        # Check target coverage
        if report.target_accounts_missing:
            issues.append({
                "type": "missing_source_coverage",
                "count": len(report.target_accounts_missing),
                "severity": "MEDIUM",
                "accounts": report.target_accounts_missing[:10],
            })
            recommendations.append(
                "Some budget accounts have no corresponding GL entries - verify these are correct"
            )

        # Check low confidence mappings
        low_confidence = [m for m in report.mappings if m["confidence"] < 0.8]
        if low_confidence:
            issues.append({
                "type": "low_confidence_mappings",
                "count": len(low_confidence),
                "severity": "LOW",
                "accounts": [m["account"] for m in low_confidence[:5]],
            })
            recommendations.append(
                "Review fuzzy/alias matches to ensure correctness"
            )

        return {
            "is_valid": len([i for i in issues if i["severity"] == "HIGH"]) == 0,
            "mapping_report": report,
            "issues": issues,
            "recommendations": recommendations,
        }
