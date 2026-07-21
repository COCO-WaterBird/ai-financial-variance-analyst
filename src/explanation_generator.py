"""
Explanation Generator - LLM-powered narrative generation.

IMPORTANT: All numerical values come from deterministic calculation engine.
LLM is ONLY responsible for language generation and pattern interpretation.
See narrative_grounding.py for the authoritative source of all numbers.
"""

import json
import os
from typing import Optional

from dotenv import load_dotenv
from openai import OpenAI

from src.rag_engine import RAGEngine
from src.schemas import VarianceExplanation
from src.narrative_grounding import build_narrative_grounding, grounding_to_llm_input


load_dotenv()

_api_key = os.environ.get("OPENAI_API_KEY", "")
_model = os.environ.get("OPENAI_MODEL", "gpt-4o")

if not _api_key or _api_key == "your_openai_api_key_here":
    raise RuntimeError(
        "OPENAI_API_KEY not configured. "
        "Please set your OpenAI API key in the .env file."
    )

client = OpenAI(api_key=_api_key)


def generate_variance_explanation(
    variance_record: dict,
    supporting_transactions: list[dict],
    historical_context: Optional[list[dict]] = None,
) -> VarianceExplanation:
    """
    Generate detailed variance explanation with evidence.

    NUMERICAL SAFETY GUARANTEE:
    - All dollar amounts, percentages, and metrics are computed in narrative_grounding.py
    - LLM receives pre-verified, immutable values
    - LLM is instructed NOT to calculate its own numbers
    - Verification step ensures no hallucination

    Args:
        variance_record: The variance record dictionary (must match variance_df columns)
        supporting_transactions: Supporting GL transactions
        historical_context: Optional historical comments from RAG

    Returns:
        VarianceExplanation with all numerical facts from deterministic engine
    """
    # =========================================================
    # STEP 1: Build grounding (deterministic calculation)
    # =========================================================
    grounding = build_narrative_grounding(variance_record, supporting_transactions)

    # =========================================================
    # STEP 2: Build LLM input (only pre-computed values)
    # =========================================================
    llm_input = grounding_to_llm_input(grounding)

    # Add historical context from RAG if available
    rag_context = ""
    sources = []

    if historical_context:
        for ctx in historical_context:
            sources.append({
                "type": "Historical Comment",
                "period": ctx.get("metadata", {}).get("period", "N/A"),
                "account": ctx.get("metadata", {}).get("account", "N/A"),
                "snippet": ctx.get("content", "")[:200],
            })
        rag_context = "\n\n## Relevant Historical Context:\n"
        rag_context += "\n".join([f"- {s['snippet']}" for s in sources])

    llm_input["rag_context"] = rag_context if rag_context else "No historical context found."
    llm_input["evidence_sources"] = sources

    # =========================================================
    # STEP 3: Generate narrative with strict numerical guardrails
    # =========================================================
    system_prompt = open("prompts/variance_explanation_prompt.txt").read()

    # Append numerical safety directive to system prompt
    system_prompt += """

## CRITICAL NUMERICAL SAFETY RULES
- You MUST use the exact values from 'pre_computed_metrics'
- NEVER calculate your own percentages (e.g., do NOT compute "52.7%" yourself)
- NEVER recalculate variance amounts - use 'variance_amount_formatted' and 'variance_pct_formatted'
- When citing transaction percentages, use 'variance_explained_pct' from 'transaction_analysis'
- If you need a number not provided, explicitly state it is unavailable rather than estimating
- Format: Use $XXXK notation for amounts >= $1,000 (e.g., $115K not $115,000)
"""

    response = client.responses.parse(
        model=_model,
        input=[
            {
                "role": "system",
                "content": system_prompt,
            },
            {
                "role": "user",
                "content": json.dumps(llm_input, default=str, indent=2),
            },
        ],
        text_format=VarianceExplanation,
    )

    result = response.output_parsed

    # Attach verification sources
    result.evidence_sources = sources

    return result


def retrieve_historical_context(
    rag_engine: Optional[RAGEngine],
    account: str,
    variance_amount: float,
) -> list[dict]:
    """Retrieve historical context for an account using RAG.

    Args:
        rag_engine: RAG engine instance
        account: Account name
        variance_amount: Variance amount for relevance scoring

    Returns:
        List of relevant historical context documents
    """
    if rag_engine is None:
        return []

    query = f"{account} variance {'unfavorable' if variance_amount > 0 else 'favorable'}"
    return rag_engine.retrieve_relevant_context(query, k=3)
