"""
AI-powered parsing of business owner email responses.
Uses an LLM to extract structured data from free-text responses.
"""
from typing import Optional
from src.schemas_workflow import BusinessResponseRecord


SYSTEM_PROMPT = """You are an FP&A assistant. Parse the business owner's email reply and extract structured data.
Return ONLY a valid JSON object with these fields (no markdown, no commentary):

{
  "summary": "2-3 sentence plain-English summary of the response",
  "root_cause": "confirmed or suspected root cause",
  "classification": "Recurring | Timing/One-time | Mixed | Unclear",
  "forecast_impact": "Brief description of forecast implications",
  "recurring_amount": <number in dollars, 0 if unknown>,
  "timing_amount": <number in dollars, 0 if unknown>,
  "one_time_amount": <number in dollars, 0 if unknown>,
  "unresolved_questions": "Any questions the owner did not answer, or N/A",
  "requires_confirmation": true if any amount is estimated or uncertain, false otherwise
}

Rules:
- recurring_amount: amount expected to repeat in future periods
- timing_amount: amount that will reverse or correct in a future period
- one_time_amount: genuinely one-time, non-recurring amounts
- If the owner did not provide dollar amounts, set amounts to 0 and set requires_confirmation=true
- Be conservative — only classify amounts as confirmed if explicitly stated by the owner
"""


def build_parser_prompt(email_body: str) -> str:
    return f"{SYSTEM_PROMPT}\n\nBusiness Owner Reply:\n{email_body}"


def parse_response_with_ai(
    email_body: str,
    client,
    model: str = "gpt-4o",
) -> dict:
    """
    Send the business response to the LLM and return a structured dict.
    Returns a dict with keys: summary, root_cause, classification,
    forecast_impact, recurring_amount, timing_amount,
    one_time_amount, unresolved_questions, requires_confirmation.
    """
    import json

    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": f"Business Owner Reply:\n{email_body}"},
    ]

    response = client.chat.completions.create(
        model=model,
        messages=messages,
        temperature=0.2,
        max_tokens=600,
    )
    raw = response.choices[0].message.content.strip()
    # Strip markdown fences if present
    if raw.startswith("```"):
        lines = raw.splitlines()
        raw = "\n".join(lines[1:-1] if lines[-1].strip() == "```" else lines[1:])

    return json.loads(raw)


def auto_fill_response_fields(
    record: BusinessResponseRecord,
    parsed: dict,
) -> BusinessResponseRecord:
    """
    Merge AI-extracted fields into a BusinessResponseRecord,
    keeping original response text intact.
    """
    return BusinessResponseRecord(
        response_id=record.response_id,
        action_id=record.action_id,
        variance_id=record.variance_id,
        respondent=record.respondent,
        original_response=record.original_response,
        ai_response_summary=parsed.get("summary", ""),
        ai_extracted_root_cause=parsed.get("root_cause", ""),
        ai_extracted_classification=parsed.get("classification", ""),
        ai_extracted_forecast_impact=parsed.get("forecast_impact", ""),
        ai_extracted_recurring_amount=float(parsed.get("recurring_amount") or 0),
        ai_extracted_timing_amount=float(parsed.get("timing_amount") or 0),
        ai_extracted_one_time_amount=float(parsed.get("one_time_amount") or 0),
        unresolved_questions=parsed.get("unresolved_questions", ""),
        response_date=record.response_date,
        gmail_message_id=record.gmail_message_id,
        gmail_thread_id=record.gmail_thread_id,
    )


def format_ai_extracted_label(value: str) -> str:
    """Add the AI-extracted disclosure label."""
    return f"{value} _(AI-extracted — Finance confirmation required)_" if value else ""
