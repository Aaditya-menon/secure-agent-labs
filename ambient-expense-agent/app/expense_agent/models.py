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


from pydantic import BaseModel, Field


class ExpenseReport(BaseModel):
    """Pydantic model representing the parsed details of an expense report."""

    amount: float = Field(description="The monetary value of the expense report.")
    submitter: str = Field(description="The person who submitted the expense report.")
    category: str = Field(
        description="The category of the expense (e.g. Travel, Meals, Software)."
    )
    description: str = Field(description="The detailed description of the expense.")
    date: str = Field(description="The date of the expense.")


class RiskReview(BaseModel):
    """Pydantic model representing the LLM's assessment of risk factors."""

    risk_score: int = Field(
        description="A risk rating score from 1 (low risk) to 10 (high risk)."
    )
    risk_factors: list[str] = Field(
        default_factory=list, description="A list of specific risk factors identified."
    )
    review_summary: str = Field(
        description="Concise summary explaining the reasoning behind the risk score."
    )


class ApprovalOutcome(BaseModel):
    """Pydantic model representing the final outcome of the expense report approval workflow."""

    status: str = Field(description="The final status: APPROVED or REJECTED.")
    reason: str = Field(
        description="The reason explaining the approval or rejection decision."
    )
    expense: ExpenseReport = Field(description="The original expense details.")
    risk_review: RiskReview | None = Field(
        default=None, description="The LLM risk review details, if applicable."
    )
