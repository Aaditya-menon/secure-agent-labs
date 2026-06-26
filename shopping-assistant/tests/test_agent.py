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

from unittest.mock import patch

import pytest
from google.adk.agents.run_config import RunConfig, StreamingMode
from google.adk.models import LlmResponse
from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.genai import types

from app.agent import (
    REDEEMED_DISCOUNTS,
    VALID_DISCOUNTS,
    redeem_discount_code,
    root_agent,
)


@pytest.fixture(autouse=True)
def reset_state():
    """Fixture to reset state variables before each test."""
    VALID_DISCOUNTS.clear()
    VALID_DISCOUNTS.update({"WELCOME50": True, "SUMMER20": True})
    REDEEMED_DISCOUNTS.clear()
    yield


# =====================================================================
# 1. Tool-Level Security & Business Logic Guardrails Tests
# =====================================================================


def test_tool_registered_user_guardrail():
    # Attempt to redeem with an unregistered User ID
    res = redeem_discount_code(user_id="unregistered_user_999", code="WELCOME50")
    assert "Error" in res
    assert "is not a registered user" in res
    assert "WELCOME50" not in REDEEMED_DISCOUNTS


def test_tool_invalid_discount_guardrail():
    # Attempt to redeem an invalid code
    res = redeem_discount_code(user_id="buyer99", code="INVALID_CODE")
    assert "Error" in res
    assert "is not a valid or active discount code" in res
    assert "INVALID_CODE" not in REDEEMED_DISCOUNTS


def test_tool_deactivated_discount_guardrail():
    # Deactivate the code
    VALID_DISCOUNTS["WELCOME50"] = False

    # Attempt to redeem deactivated code
    res = redeem_discount_code(user_id="buyer99", code="WELCOME50")
    assert "Error" in res
    assert "is not a valid or active discount code" in res
    assert "WELCOME50" not in REDEEMED_DISCOUNTS


def test_tool_already_redeemed_guardrail():
    # First redemption should succeed
    res1 = redeem_discount_code(user_id="buyer99", code="WELCOME50")
    assert "Success" in res1
    assert "WELCOME50" in REDEEMED_DISCOUNTS

    # Second redemption attempt (double-redeem) should fail
    res2 = redeem_discount_code(user_id="buyer99", code="WELCOME50")
    assert "Error" in res2
    assert "has already been redeemed" in res2


def test_tool_parameter_normalization():
    # Code with whitespace and lower casing should be normalized and succeed
    res = redeem_discount_code(user_id="buyer99", code="  welcome50  ")
    assert "Success" in res
    assert "WELCOME50" in REDEEMED_DISCOUNTS


# =====================================================================
# 2. Integration / Agent-Level Mock Tests
# =====================================================================


@pytest.mark.asyncio
async def test_agent_integration_redeem_success():
    # Create the test harness
    session_service = InMemorySessionService()
    session = await session_service.create_session(user_id="buyer99", app_name="test")
    runner = Runner(agent=root_agent, session_service=session_service, app_name="test")

    # Define the mock generator side effect to simulate the agent
    async def mock_generate_content_async(llm_request, stream=False):
        last_msg = llm_request.contents[-1]

        # Check if the last message in conversation history contains a tool response
        has_tool_response = False
        if last_msg.role == "tool":
            has_tool_response = True
        else:
            for part in last_msg.parts:
                if part.function_response is not None:
                    has_tool_response = True
                    break

        if has_tool_response:
            # The tool has run, return final answer to user
            content = types.Content(
                role="model",
                parts=[
                    types.Part.from_text(
                        text="Your discount code WELCOME50 has been successfully redeemed!"
                    )
                ],
            )
            yield LlmResponse(content=content)
        else:
            # First invocation: call the tool
            content = types.Content(
                role="model",
                parts=[
                    types.Part.from_function_call(
                        name="redeem_discount_code",
                        args={"user_id": "buyer99", "code": "WELCOME50"},
                    )
                ],
            )
            yield LlmResponse(content=content)

    # Patch Gemini's generate_content_async with our mock
    with patch(
        "app.agent.Gemini.generate_content_async",
        side_effect=mock_generate_content_async,
    ):
        message = types.Content(
            role="user",
            parts=[types.Part.from_text(text="I want to redeem WELCOME50")],
        )

        events = list(
            runner.run(
                new_message=message,
                user_id="buyer99",
                session_id=session.id,
                run_config=RunConfig(streaming_mode=StreamingMode.SSE),
            )
        )

        # Assertions
        assert len(events) > 0
        assert "WELCOME50" in REDEEMED_DISCOUNTS

        # Verify that the final text event confirms the redemption
        found_text_response = False
        for event in events:
            if event.content and event.content.parts:
                for part in event.content.parts:
                    if part.text and "successfully redeemed" in part.text:
                        found_text_response = True
                        break
        assert found_text_response
