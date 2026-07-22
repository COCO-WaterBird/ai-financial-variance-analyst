# AI Financial Variance Analyst

An intelligent financial variance analysis tool powered by AI that compares budgeted vs. actual financial data, detects anomalies, and generates contextual explanations for variances.

## Features

- **Budget vs. Actual Analysis**: Compare financial performance against budgets
- **Anomaly Detection**: Automatically identify unusual transactions or patterns
- **Transaction Analysis**: Deep dive into general ledger transactions
- **RAG-Powered Explanations**: Use retrieval-augmented generation to explain variances with historical context
- **Interactive Reports**: Export detailed variance analysis reports in Excel format

## Installation

1. Clone the repository:
```bash
git clone <repository-url>
cd ai-financial-variance-analyst
```

2. Create a virtual environment and install dependencies:
```bash
python -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate
pip install -r requirements.txt
```

3. Configure environment variables:
```bash
cp .env.example .env
# Edit .env and add your OpenAI API key
```

4. Prepare your data files:
   - Place `budget_actual.xlsx` in `data/raw/`
   - Place `gl_transactions.xlsx` in `data/raw/`
   - Place `historical_comments.xlsx` in `data/raw/`

## Usage

Run the analysis:

```bash
python app.py
python3 -m streamlit run app.py

## Project Structure

```
ai-financial-variance-analyst/
├── app.py                 # Main application entry point
├── data/
│   ├── raw/               # Source data files
│   └── processed/         # Processed data
├── output/                # Generated reports
├── src/                   # Source modules
├── prompts/               # AI prompt templates
├── vector_store/          # RAG vector storage
└── tests/                 # Unit tests
```

## Data Format

### budget_actual.xlsx
| Account | Budget | Actual | Variance |
|---------|--------|--------|----------|
| Revenue - Product A | 100000 | 95000 | -5000 |

### gl_transactions.xlsx
| Date | Account | Description | Debit | Credit |
|------|---------|-------------|-------|--------|
| 2024-01-15 | Revenue | Sales | 0 | 5000 |

### historical_comments.xlsx
| Account | Period | Comment | Category |
|---------|--------|---------|----------|

## License

MIT License
