"""
Unit tests for account_mapper module.

Tests verify that account mappings work correctly and
catch mismatches that could cause false variance calculations.
"""

import pytest
import json
import os
from src.account_mapper import (
    AccountMapper,
    AccountMapping,
    MappingGroup,
    MappingReport,
    MappingStatus,
)


class TestAccountMapping:
    """Test individual mapping logic."""

    def test_exact_match(self):
        """Exact match should work for identical strings."""
        mapping = AccountMapping(
            source_account="6200-Direct Labor",
            target_account="Direct Labor",
            match_type="exact",
        )

        assert mapping.matches("6200-Direct Labor") is True
        assert mapping.matches("Direct Labor") is False
        assert mapping.matches("6200-Direct Labor ") is False

    def test_pattern_match(self):
        """Pattern match should work with regex."""
        mapping = AccountMapping(
            source_account="materials",
            target_account="Manufacturing Materials",
            match_type="pattern",
            pattern=r"materials?|components?|parts",
        )

        assert mapping.matches("Raw Materials") is True
        assert mapping.matches("Components") is True
        assert mapping.matches("Parts Inventory") is True
        assert mapping.matches("Labor") is False

    def test_alias_match(self):
        """Alias match should work as substring match."""
        mapping = AccountMapping(
            source_account="Manufacturing Materials",
            target_account="Materials",
            match_type="alias",
        )

        assert mapping.matches("Manufacturing Materials - Automotive") is True
        assert mapping.matches("Raw Manufacturing Materials") is True
        assert mapping.matches("Labor") is False


class TestMappingGroup:
    """Test many-to-one mapping groups."""

    def test_single_source(self):
        """Group with single source should work."""
        group = MappingGroup(
            target_account="Total Labor",
            source_accounts=["Direct Labor", "Indirect Labor"],
        )

        assert "Direct Labor" in group.source_accounts
        assert "Indirect Labor" in group.source_accounts

    def test_string_to_list_conversion(self):
        """Single string should be converted to list."""
        group = MappingGroup(
            target_account="Total Labor",
            source_accounts="Direct Labor",
        )

        assert isinstance(group.source_accounts, list)
        assert group.source_accounts == ["Direct Labor"]


class TestAccountMapper:
    """Test the AccountMapper class."""

    def test_exact_mapping(self):
        """Exact mappings should be found."""
        mapper = AccountMapper(
            mappings=[
                AccountMapping("6200-Direct Labor", "Direct Labor", "exact"),
                AccountMapping("6100-Overhead", "Manufacturing Overhead", "exact"),
            ]
        )

        target, status, confidence = mapper.map_account("6200-Direct Labor")
        assert target == "Direct Labor"
        assert status == MappingStatus.MAPPED
        assert confidence == 1.0

    def test_pattern_mapping(self):
        """Pattern mappings should work."""
        mapper = AccountMapper(
            mappings=[
                AccountMapping(
                    "materials",
                    "Manufacturing Materials",
                    "pattern",
                    pattern=r"materials?|components",
                ),
            ]
        )

        target, status, confidence = mapper.map_account("Raw Materials")
        assert target == "Manufacturing Materials"
        assert status == MappingStatus.MAPPED

    def test_alias_mapping(self):
        """Alias mappings should work."""
        mapper = AccountMapper(
            mappings=[
                AccountMapping(
                    "Manufacturing Materials",
                    "Materials",
                    "alias",
                ),
            ]
        )

        target, status, confidence = mapper.map_account("Manufacturing Materials - Automotive")
        assert target == "Materials"
        assert status == MappingStatus.MAPPED

    def test_unmapped_account(self):
        """Unmapped accounts should return UNMAPPED status."""
        mapper = AccountMapper(mappings=[])

        target, status, confidence = mapper.map_account("Unknown Account")
        assert target is None
        assert status == MappingStatus.UNMAPPED
        assert confidence == 0.0

    def test_group_mapping(self):
        """Group mappings should work for many-to-one."""
        mapper = AccountMapper(
            groups=[
                MappingGroup(
                    target_account="Total Labor",
                    source_accounts=["6200-Direct Labor", "6210-Indirect Labor"],
                ),
            ]
        )

        target, status, confidence = mapper.map_account("6200-Direct Labor")
        assert target == "Total Labor"
        assert status == MappingStatus.MAPPED
        assert confidence == 1.0

        target, status, confidence = mapper.map_account("6210-Indirect Labor")
        assert target == "Total Labor"

    def test_priority_exact_over_group(self):
        """Exact mappings should take priority over groups."""
        mapper = AccountMapper(
            mappings=[
                AccountMapping("Direct Labor", "Specific Labor", "exact"),
            ],
            groups=[
                MappingGroup("Total Labor", ["Direct Labor", "Indirect Labor"]),
            ],
        )

        target, status, confidence = mapper.map_account("Direct Labor")
        assert target == "Specific Labor"

    def test_case_insensitive_by_default(self):
        """Mapping should be case-insensitive by default."""
        mapper = AccountMapper(
            mappings=[
                AccountMapping("Direct Labor", "Labor", "exact"),
            ]
        )

        target, status, _ = mapper.map_account("direct labor")
        assert target == "Labor"

        target, status, _ = mapper.map_account("DIRECT LABOR")
        assert target == "Labor"

    def test_case_sensitive_option(self):
        """Case-sensitive option should work."""
        mapper = AccountMapper(
            mappings=[
                AccountMapping("Direct Labor", "Labor", "exact"),
            ],
            case_sensitive=True,
        )

        target, status, _ = mapper.map_account("direct labor")
        assert target is None  # No match due to case

        target, status, _ = mapper.map_account("Direct Labor")
        assert target == "Labor"


class TestMapAccounts:
    """Test batch account mapping."""

    def test_map_accounts_report(self):
        """Map accounts should generate a report."""
        mapper = AccountMapper(
            mappings=[
                AccountMapping("Account A", "Target A", "exact"),
                AccountMapping("Account B", "Target B", "exact"),
            ]
        )

        report = mapper.map_accounts(["Account A", "Account B", "Account C"])

        assert report.total_source_accounts == 3
        assert report.mapped_count == 2
        assert report.unmapped_count == 1
        assert report.unmapped_accounts[0]["account"] == "Account C"

    def test_target_accounts_coverage(self):
        """Report should show which target accounts are covered."""
        mapper = AccountMapper(
            mappings=[
                AccountMapping("Account A", "Target A", "exact"),
                AccountMapping("Account B", "Target B", "exact"),
            ]
        )

        report = mapper.map_accounts(
            ["Account A", "Account B"],
            target_accounts=["Target A", "Target B", "Target C"],
        )

        assert "Target A" in report.target_accounts_found
        assert "Target B" in report.target_accounts_found
        assert "Target C" in report.target_accounts_missing

    def test_ambiguous_accounts(self):
        """Ambiguous mappings should be reported when multiple patterns match."""
        mapper = AccountMapper(
            mappings=[
                AccountMapping("X", "Target 1", "pattern", pattern="B"),
                AccountMapping("Y", "Target 2", "pattern", pattern="A|B"),
            ]
        )

        # "B" matches both patterns: pattern "B" and pattern "A|B"
        report = mapper.map_accounts(["B"])

        assert report.ambiguous_count == 1
        assert report.ambiguous_accounts[0]["status"] == "ambiguous"


class TestValidation:
    """Test validation functionality."""

    def test_validation_with_issues(self):
        """Validation should catch unmapped accounts."""
        mapper = AccountMapper(
            mappings=[
                AccountMapping("Account A", "Target A", "exact"),
            ]
        )

        validation = mapper.validate(
            source_accounts=["Account A", "Account B", "Account C"],
            target_accounts=["Target A", "Target B"],
        )

        assert validation["is_valid"] is False
        assert len(validation["issues"]) > 0
        assert any(i["type"] == "unmapped_accounts" for i in validation["issues"])

    def test_validation_clean(self):
        """Validation should pass for clean mappings."""
        mapper = AccountMapper(
            mappings=[
                AccountMapping("Account A", "Target A", "exact"),
                AccountMapping("Account B", "Target B", "exact"),
            ]
        )

        validation = mapper.validate(
            source_accounts=["Account A", "Account B"],
            target_accounts=["Target A", "Target B"],
        )

        assert validation["is_valid"] is True
        assert len(validation["issues"]) == 0


class TestPersistence:
    """Test save/load functionality."""

    def test_to_config(self, tmp_path):
        """Mapper should serialize to config."""
        mapper = AccountMapper(
            mappings=[
                AccountMapping("Account A", "Target A", "exact"),
                AccountMapping("B", "Target B", "pattern", pattern="b"),
            ],
            groups=[
                MappingGroup("Total", ["C", "D"]),
            ],
        )

        config_path = tmp_path / "test_mapping.json"
        mapper.to_config(str(config_path))

        # Load and verify
        with open(config_path) as f:
            config = json.load(f)

        assert len(config["mappings"]) == 2
        assert len(config["groups"]) == 1
        assert config["groups"][0]["target_account"] == "Total"

    def test_from_config(self, tmp_path):
        """Mapper should load from config."""
        config = {
            "case_sensitive": False,
            "mappings": [
                {
                    "source_account": "Account A",
                    "target_account": "Target A",
                    "match_type": "exact",
                    "confidence": 1.0,
                    "notes": "",
                },
            ],
            "groups": [
                {
                    "target_account": "Total",
                    "source_accounts": ["C", "D"],
                    "notes": "",
                },
            ],
        }

        config_path = tmp_path / "test_mapping.json"
        with open(config_path, "w") as f:
            json.dump(config, f)

        mapper = AccountMapper.from_config(str(config_path))

        assert len(mapper.mappings) == 1
        assert len(mapper.groups) == 1
        target, status, _ = mapper.map_account("Account A")
        assert target == "Target A"


class TestRealWorldScenarios:
    """Test with realistic scenarios."""

    def test_gl_to_budget_mapping(self):
        """Simulate GL to budget account mapping."""
        # GL accounts (from source system)
        gl_accounts = [
            "6100-Mfg Overhead",
            "6200-Direct Labor",
            "6300-Raw Materials",
            "7100-Utilities",
            "7200-Rent",
            "7300-Insurance",
            "9000-Miscellaneous",
        ]

        # Budget structure
        budget_accounts = [
            "Manufacturing Overhead",
            "Direct Labor",
            "Manufacturing Materials",
            "Facilities",
            "Administrative",
        ]

        # Build mapper from config
        mapper = AccountMapper(
            mappings=[
                AccountMapping("6100-Mfg Overhead", "Manufacturing Overhead", "exact"),
                AccountMapping("6200-Direct Labor", "Direct Labor", "exact"),
                AccountMapping("6300-Raw Materials", "Manufacturing Materials", "exact"),
                AccountMapping("7100-Utilities", "Facilities", "alias"),
                AccountMapping("7200-Rent", "Facilities", "alias"),
                AccountMapping("7300-Insurance", "Administrative", "alias"),
            ]
        )

        report = mapper.map_accounts(gl_accounts, budget_accounts)

        # Should have unmapped accounts (utilities, rent, insurance -> Facilities)
        assert report.unmapped_count == 1  # 9000-Miscellaneous
        assert report.mapped_count == 6

        # Utilities and Rent should both map to Facilities
        utilities_mapping = next(m for m in report.mappings if m["account"] == "7100-Utilities")
        rent_mapping = next(m for m in report.mappings if m["account"] == "7200-Rent")
        assert utilities_mapping["target_account"] == "Facilities"
        assert rent_mapping["target_account"] == "Facilities"

        print(f"\n{report.get_summary()}")

    def test_many_to_one_aggregation(self):
        """Test scenario where multiple GL accounts map to one budget line."""
        mapper = AccountMapper(
            groups=[
                MappingGroup(
                    target_account="Total Labor Costs",
                    source_accounts=[
                        "6200-Direct Labor",
                        "6210-Indirect Labor",
                        "6220-Payroll Taxes",
                        "6230-Employee Benefits",
                        "6240-Contract Labor",
                    ],
                ),
            ]
        )

        gl_accounts = [
            "6200-Direct Labor",
            "6210-Indirect Labor",
            "6220-Payroll Taxes",
        ]

        report = mapper.map_accounts(gl_accounts)

        assert report.mapped_count == 3
        assert all(m["target_account"] == "Total Labor Costs" for m in report.mappings)

    def test_detect_mapping_errors(self):
        """
        Detect scenarios where mapping might be wrong.
        This is the key value of explicit mapping.
        """
        mapper = AccountMapper(
            mappings=[
                # Intentionally wrong - same source mapping to different targets
                AccountMapping("6300-Materials", "Manufacturing Materials", "exact"),
                AccountMapping("6300-Materials", "R&D Materials", "exact"),
            ]
        )

        target, status, confidence = mapper.map_account("6300-Materials")

        # With duplicate source accounts, last one wins (but this should be caught in validation)
        assert target == "R&D Materials"  # Last mapping wins

        # In practice, validation should catch duplicate sources
        # For now, this test documents the behavior

    def test_account_number_vs_name(self):
        """Handle accounts identified by number vs name."""
        mapper = AccountMapper(
            mappings=[
                AccountMapping("6100-Mfg Overhead", "Manufacturing Overhead", "exact"),
                AccountMapping("Manufacturing Overhead", "Manufacturing Overhead", "exact"),
            ]
        )

        # Both should map correctly
        target1, _, _ = mapper.map_account("6100-Mfg Overhead")
        target2, _, _ = mapper.map_account("Manufacturing Overhead")

        assert target1 == "Manufacturing Overhead"
        assert target2 == "Manufacturing Overhead"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
