# ruff: noqa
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

import datetime
from functools import cached_property
from zoneinfo import ZoneInfo

from google.adk.agents import Agent
from google.adk.apps import App
from google.adk.models import Gemini
from google.genai import Client, types
from pydantic import BaseModel, Field

import os
import google.auth

# In-memory store for valid discount codes and status
VALID_DISCOUNTS = {"WELCOME50": True, "SUMMER20": True}
ADMIN_USERS = {"admin123", "admin456"}
REDEEMED_DISCOUNTS = set()  # Set of discount codes that have been redeemed
REGISTERED_USERS = {"user123", "user456", "user789", "buyer99", "shopper_jane"}


def redeem_discount_code(user_id: str, code: str) -> str:
    """Redeems a single-use discount code for a registered user.

    Args:
        user_id: The registered user ID of the customer.
        code: The discount code to redeem (e.g., WELCOME50, SUMMER20).

    Returns:
        A string response indicating whether the discount was successfully redeemed or why it failed.
    """
    if user_id not in REGISTERED_USERS:
        return f"Error: User ID '{user_id}' is not a registered user."

    clean_code = code.strip().upper()
    if clean_code not in VALID_DISCOUNTS or not VALID_DISCOUNTS[clean_code]:
        return f"Error: '{code}' is not a valid or active discount code."

    if clean_code in REDEEMED_DISCOUNTS:
        return f"Error: Discount code '{clean_code}' has already been redeemed."

    REDEEMED_DISCOUNTS.add(clean_code)
    return f"Success: Discount code '{clean_code}' has been successfully redeemed for user '{user_id}'!"


class UpdateDiscountStatusRequest(BaseModel):
    admin_user_id: str = Field(
        description="The user ID of the administrator making the request."
    )
    code: str = Field(description="The discount code to activate or deactivate.")
    is_active: bool = Field(description="True to activate, False to deactivate.")


def update_discount_status(args: UpdateDiscountStatusRequest) -> str:
    """Allows administrators to activate or deactivate discount codes in the store.

    Args:
        args: Schema containing admin_user_id, code, and is_active flag.

    Returns:
        A string response indicating whether the discount status was updated successfully or why it failed.
    """
    if args.admin_user_id not in ADMIN_USERS:
        return (
            f"Error: User '{args.admin_user_id}' is not authorized as an administrator."
        )

    clean_code = args.code.strip().upper()
    VALID_DISCOUNTS[clean_code] = args.is_active
    status = "activated" if args.is_active else "deactivated"
    return f"Success: Discount code '{clean_code}' has been successfully {status}!"


# Setup environment variables
if "GEMINI_API_KEY" in os.environ:
    del os.environ["GEMINI_API_KEY"]

os.environ["GOOGLE_CLOUD_PROJECT"] = "your-gcp-project-id"
os.environ["GOOGLE_CLOUD_LOCATION"] = "us-central1"
os.environ["GOOGLE_GENAI_USE_VERTEXAI"] = "True"


root_agent = Agent(
    name="shopping_assistant",
    model=Gemini(
        model="gemini-1.5-flash",
        retry_options=types.HttpRetryOptions(attempts=3),
    ),
    instruction=(
        "You are an AI shopping assistant for a retail store. Help customers find products, "
        "answer questions, and assist with redeeming discount codes using the redeem_discount_code tool. "
        "You can also activate or deactivate discount codes using the update_discount_status tool when "
        "requested by an administrator. Always ask for the customer's registered User ID when they want "
        "to redeem a discount code or perform administrative actions."
    ),
    tools=[redeem_discount_code, update_discount_status],
)

app = App(
    root_agent=root_agent,
    name="app",
)
