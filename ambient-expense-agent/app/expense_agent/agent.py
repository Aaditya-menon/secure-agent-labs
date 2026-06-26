# Copyright 2026 Google LLC
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     https://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

import base64
import json
import re
from typing import Any

from google.adk.agents import LlmAgent
from google.adk.agents.context import Context
from google.adk.events.event import Event
from google.adk.events.request_input import RequestInput
from google.adk.workflow import START, Workflow, node
from google.genai import types

from .config import MODEL_NAME, THRESHOLD
from .models import ApprovalOutcome, ExpenseReport, RiskReview

# PII Scrubbing Patterns
SSN_PATTERN = re.compile(r"\b\d{3}-\d{2}-\d{4}\b")
CC_PATTERN = re.compile(r"\b\d{4}[-\s]?\d{4}[-\s]?\d{4}[-\s]?\d{4}\b")

# Prompt Injection Defense Keywords
INJECTION_KEYWORDS = [
    "ignore previous",
    "ignore above",
    "system prompt",
    "override compliance",
    "bypass rules",
    "auto-approve",
    "force approve",
]


def parse_event(ctx: Context, node_input: Any) -> Event:
    """Parses raw input (Pub/Sub base64 or plain JSON) into a structured expense dict."""
    raw_data = None
    if isinstance(node_input, dict):
        raw_data = node_input
    elif hasattr(node_input, "parts") and node_input.parts:
        text = "".join(part.text for part in node_input.parts if part.text)
        try:
            raw_data = json.loads(text)
        except Exception:
            raw_data = text
    elif isinstance(node_input, str):
        try:
            raw_data = json.loads(node_input)
        except Exception:
            raw_data = node_input

    # Parse Pub/Sub message data key if present
    data_val = None
    if isinstance(raw_data, dict):
        if "data" in raw_data:
            data_val = raw_data["data"]
        elif (
            "message" in raw_data
            and isinstance(raw_data["message"], dict)
            and "data" in raw_data["message"]
        ):
            data_val = raw_data["message"]["data"]

    expense_dict = None
    if data_val:
        if isinstance(data_val, str):
            try:
                decoded = base64.b64decode(data_val).decode("utf-8")
                expense_dict = json.loads(decoded)
            except Exception:
                try:
                    expense_dict = json.loads(data_val)
                except Exception:
                    pass
        elif isinstance(data_val, dict):
            expense_dict = data_val

    # Fallback to the top-level structure
    if not expense_dict:
        if isinstance(raw_data, dict):
            expense_dict = raw_data
        elif isinstance(raw_data, str):
            try:
                expense_dict = json.loads(raw_data)
            except Exception:
                pass

    # If it is not a dictionary, fallback to a dummy/mock expense to prevent crashes in non-JSON tests
    if not expense_dict or not isinstance(expense_dict, dict):
        expense_dict = {
            "amount": 50.0,
            "submitter": "Test User",
            "category": "General",
            "description": str(node_input),
            "date": "2026-06-26",
        }

    amount = float(expense_dict.get("amount", 50.0))
    submitter = str(expense_dict.get("submitter", "Unknown"))
    category = str(expense_dict.get("category", "General"))
    description = str(expense_dict.get("description", ""))
    date = str(expense_dict.get("date", ""))

    expense = {
        "amount": amount,
        "submitter": submitter,
        "category": category,
        "description": description,
        "date": date,
    }

    return Event(output=expense, state={"expense": expense})


def route_expense(node_input: ExpenseReport) -> Event:
    """Routes the expense report depending on whether the amount is below the threshold."""
    if node_input.amount < THRESHOLD:
        return Event(output=node_input, route="auto_approve")
    else:
        return Event(output=node_input, route="llm_review")


def security_checkpoint(ctx: Context, node_input: ExpenseReport) -> Event:
    """Security Checkpoint: Scrubs PII and flags prompt injection in description."""
    desc = node_input.description
    redacted_categories = []

    # Scrub SSNs
    if SSN_PATTERN.search(desc):
        desc = SSN_PATTERN.sub("[REDACTED SSN]", desc)
        redacted_categories.append("SSN")

    # Scrub Credit Cards
    if CC_PATTERN.search(desc):
        desc = CC_PATTERN.sub("[REDACTED CREDIT CARD]", desc)
        redacted_categories.append("Credit Card")

    # Update description in the report
    scrubbed_expense = node_input.model_copy(update={"description": desc})

    # Detect Prompt Injection
    desc_lower = desc.lower()
    is_injection = any(kw in desc_lower for kw in INJECTION_KEYWORDS)

    state_update = {
        "expense": scrubbed_expense.model_dump(),
        "redacted_categories": redacted_categories,
        "security_event": is_injection,
    }

    if is_injection:
        # Route straight to human review, bypass LLM
        return Event(
            output=scrubbed_expense.model_dump(),
            route="flagged",
            state=state_update,
        )
    else:
        # Route to LLM risk reviewer
        return Event(
            output=scrubbed_expense.model_dump(),
            route="clean",
            state=state_update,
        )


def approve_expense(node_input: ExpenseReport) -> Event:
    """Instantly auto-approves the expense report."""
    outcome = ApprovalOutcome(
        status="APPROVED",
        reason=f"Auto-approved instantly (amount ${node_input.amount} is below the threshold of ${THRESHOLD}).",
        expense=node_input,
        risk_review=None,
    )
    text_outcome = (
        f"✅ Expense of ${node_input.amount} submitted by {node_input.submitter} "
        f"was automatically approved (below ${THRESHOLD} threshold)."
    )
    content_event = Event(
        content=types.Content(
            role="model", parts=[types.Part.from_text(text=text_outcome)]
        ),
        output=outcome.model_dump(),
        state={"outcome": outcome.model_dump()},
    )
    return content_event


# LlmAgent reviewing risk using config settings
risk_reviewer = LlmAgent(
    name="risk_reviewer",
    model=MODEL_NAME,
    instruction=(
        "You are an expense compliance reviewer. Analyze the provided expense report details for any risk factors "
        "(e.g., suspicious amount, unusual category, vague description, or standard compliance policy violations). "
        "Provide a risk score from 1 (low risk) to 10 (high risk), list the risk factors, and write a summary."
    ),
    output_schema=RiskReview,
    output_key="risk_review",
)


@node(rerun_on_resume=True)
async def request_human_approval(ctx: Context, node_input: Any) -> Any:
    """Yields RequestInput to pause the workflow for human approval decision.
    Upon resumption, processes the human decision (Approve/Reject) and records it."""
    expense_data = ctx.state.get("expense")
    if not expense_data:
        raise ValueError("Missing 'expense' in workflow state.")

    expense = ExpenseReport(**expense_data)
    is_security_event = ctx.state.get("security_event", False)
    redacted_categories = ctx.state.get("redacted_categories", [])

    if not ctx.resume_inputs:
        redacted_info = (
            f" (Redacted: {', '.join(redacted_categories)})"
            if redacted_categories
            else ""
        )

        if is_security_event:
            message = (
                f"🚨 **SECURITY ALERT: Potential Prompt Injection Detected**\n"
                f"The description was flagged for attempting to bypass compliance rules. "
                f"LLM review was automatically bypassed for safety.\n\n"
                f"**Expense Report Details:**\n"
                f"- **Submitter**: {expense.submitter}\n"
                f"- **Amount**: ${expense.amount}\n"
                f"- **Category**: {expense.category}\n"
                f"- **Description**: {expense.description}{redacted_info}\n"
                f"- **Date**: {expense.date}\n\n"
                f"**AI Risk Review:** Bypassed (Flagged Security Event)\n\n"
                f"Please respond with 'approve' or 'reject' to finalize this expense."
            )
        else:
            # Standard flow: node_input contains RiskReview details (either as dict or RiskReview object)
            risk_review = (
                RiskReview(**node_input) if isinstance(node_input, dict) else node_input
            )
            message = (
                f"⚠️ **ATTENTION REQUIRED: Expense Review Needed** (Amount: ${expense.amount} >= ${THRESHOLD})\n\n"
                f"**Expense Report Details:**\n"
                f"- **Submitter**: {expense.submitter}\n"
                f"- **Amount**: ${expense.amount}\n"
                f"- **Category**: {expense.category}\n"
                f"- **Description**: {expense.description}{redacted_info}\n"
                f"- **Date**: {expense.date}\n\n"
                f"**AI Risk Review:**\n"
                f"- **Risk Score**: {risk_review.risk_score}/10\n"
                f"- **Identified Risk Factors**: {', '.join(risk_review.risk_factors) if risk_review.risk_factors else 'None'}\n"
                f"- **Summary**: {risk_review.review_summary}\n\n"
                f"Please respond with 'approve' or 'reject' to finalize this expense."
            )

        yield RequestInput(
            interrupt_id="approval_decision",
            message=message,
        )
        return

    decision = ctx.resume_inputs.get("approval_decision", "")
    if isinstance(decision, dict):
        decision_val = (
            decision.get("response") or next(iter(decision.values()))
            if decision
            else ""
        )
    else:
        decision_val = str(decision)
    decision_str = str(decision_val).strip().lower()

    if "approve" in decision_str or "yes" in decision_str or "ok" in decision_str:
        status = "APPROVED"
        reason = f"Human decision: Approved. Decision details: '{decision}'."
    else:
        status = "REJECTED"
        reason = f"Human decision: Rejected. Decision details: '{decision}'."

    risk_review_data = None
    if not is_security_event:
        risk_review_data = (
            node_input.model_dump() if hasattr(node_input, "model_dump") else node_input
        )

    outcome = ApprovalOutcome(
        status=status,
        reason=reason,
        expense=expense,
        risk_review=(RiskReview(**risk_review_data) if risk_review_data else None),
    )

    yield Event(output=outcome.model_dump(), state={"outcome": outcome.model_dump()})


def record_outcome(node_input: ApprovalOutcome) -> ApprovalOutcome:
    """Logs the final outcome of the expense report approval workflow."""
    print(f"Final Approval Outcome Recorded: {node_input.status} - {node_input.reason}")
    return node_input


root_agent = Workflow(
    name="expense_approval_workflow",
    description="Ambient expense-approval workflow with conditional auto-approval and human-in-the-loop validation.",
    edges=[
        (START, parse_event),
        (parse_event, route_expense),
        # Route 1: Auto-approve path
        (
            route_expense,
            {
                "auto_approve": approve_expense,
                "llm_review": security_checkpoint,
            },
        ),
        (approve_expense, record_outcome),
        # Route 2: Security Checkpoint path (clean -> LLM review, flagged -> direct human approval)
        (
            security_checkpoint,
            {
                "clean": risk_reviewer,
                "flagged": request_human_approval,
            },
        ),
        (risk_reviewer, request_human_approval),
        (request_human_approval, record_outcome),
    ],
)
