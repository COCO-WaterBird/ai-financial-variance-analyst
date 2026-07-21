import pandas as pd

# Create sample budget vs actual data
budget_actual = pd.DataFrame({
    "Account": [
        "4000-Revenue-ProductA",
        "4001-Revenue-ProductB",
        "4002-Revenue-Service",
        "5000-COGS-Materials",
        "5001-COGS-Labor",
        "5002-COGS-Overhead",
        "6100-Operating-Marketing",
        "6200-Operating-Salaries",
        "6300-Operating-Rent",
        "6400-Operating-Utilities"
    ],
    "Budget": [
        500000, 350000, 150000,
        200000, 150000, 100000,
        80000, 200000, 60000, 40000
    ],
    "Actual": [
        480000, 380000, 145000,
        210000, 155000, 95000,
        95000, 195000, 60000, 45000
    ]
})

budget_actual.to_excel("data/raw/budget_actual.xlsx", index=False)
print("Created: data/raw/budget_actual.xlsx")

# Create sample GL transactions
import numpy as np
from datetime import datetime, timedelta

np.random.seed(42)
dates = [datetime(2024, 1, 1) + timedelta(days=i) for i in range(50)]

gl_transactions = pd.DataFrame({
    "Date": dates,
    "Account": np.random.choice(budget_actual["Account"], 50),
    "Description": np.random.choice([
        "Invoice Payment", "Vendor Payment", "Customer Receipt",
        "Monthly Expense", "Payroll", "Utilities", "Supplies"
    ], 50),
    "Debit": np.random.uniform(1000, 50000, 50).round(2),
    "Credit": np.random.uniform(1000, 50000, 50).round(2)
})

gl_transactions.to_excel("data/raw/gl_transactions.xlsx", index=False)
print("Created: data/raw/gl_transactions.xlsx")

# Create sample historical comments
historical_comments = pd.DataFrame({
    "Account": [
        "4000-Revenue-ProductA",
        "4000-Revenue-ProductA",
        "5000-COGS-Materials",
        "6100-Operating-Marketing",
        "6200-Operating-Salaries"
    ],
    "Period": ["Q1 2023", "Q2 2023", "Q4 2023", "Q3 2023", "Q1 2023"],
    "Comment": [
        "Seasonal slowdown in January due to market conditions",
        "Successfully launched new product line, exceeded targets",
        "Raw material costs increased due to supply chain issues",
        "Increased marketing spend for brand awareness campaign",
        "Hired additional staff for expansion, higher payroll costs"
    ],
    "Category": ["Revenue", "Revenue", "COGS", "Marketing", "Salaries"]
})

historical_comments.to_excel("data/raw/historical_comments.xlsx", index=False)
print("Created: data/raw/historical_comments.xlsx")

print("\nAll sample data files created successfully!")
