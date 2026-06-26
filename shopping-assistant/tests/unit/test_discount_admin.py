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

import pytest

from app.agent import (
    REDEEMED_DISCOUNTS,
    VALID_DISCOUNTS,
    UpdateDiscountStatusRequest,
    redeem_discount_code,
    update_discount_status,
)


@pytest.fixture(autouse=True)
def reset_state():
    """Fixture to reset state variables before each test."""
    VALID_DISCOUNTS.clear()
    VALID_DISCOUNTS.update({"WELCOME50": True, "SUMMER20": True})
    REDEEMED_DISCOUNTS.clear()
    yield


def test_update_discount_status_admin_auth():
    # Test valid administrator can change status
    req = UpdateDiscountStatusRequest(
        admin_user_id="admin123", code="WELCOME50", is_active=False
    )
    res = update_discount_status(req)
    assert "Success" in res
    assert VALID_DISCOUNTS["WELCOME50"] is False

    # Test non-administrator cannot change status
    req_bad = UpdateDiscountStatusRequest(
        admin_user_id="user123", code="WELCOME50", is_active=True
    )
    res_bad = update_discount_status(req_bad)
    assert "Error" in res_bad
    assert "not authorized" in res_bad
    assert VALID_DISCOUNTS["WELCOME50"] is False  # State unchanged


def test_redeem_deactivated_discount():
    # Deactivate the discount code
    req = UpdateDiscountStatusRequest(
        admin_user_id="admin456", code="WELCOME50", is_active=False
    )
    update_discount_status(req)

    # Attempt to redeem deactivated discount code
    res = redeem_discount_code(user_id="user123", code="WELCOME50")
    assert "Error" in res
    assert "not a valid or active discount code" in res


def test_redeem_reactivated_discount():
    # Deactivate the discount code
    req = UpdateDiscountStatusRequest(
        admin_user_id="admin456", code="WELCOME50", is_active=False
    )
    update_discount_status(req)

    # Reactivate the discount code
    req_active = UpdateDiscountStatusRequest(
        admin_user_id="admin456", code="WELCOME50", is_active=True
    )
    update_discount_status(req_active)

    # Attempt to redeem reactivated discount code
    res = redeem_discount_code(user_id="user123", code="WELCOME50")
    assert "Success" in res
    assert "successfully redeemed" in res


def test_reactivation_retains_redemption_rules():
    # User redeems a code
    res = redeem_discount_code(user_id="user123", code="WELCOME50")
    assert "Success" in res

    # Deactivate code
    req = UpdateDiscountStatusRequest(
        admin_user_id="admin456", code="WELCOME50", is_active=False
    )
    update_discount_status(req)

    # Reactivate code
    req_active = UpdateDiscountStatusRequest(
        admin_user_id="admin456", code="WELCOME50", is_active=True
    )
    update_discount_status(req_active)

    # User attempts to double-redeem
    res_double = redeem_discount_code(user_id="user123", code="WELCOME50")
    assert "Error" in res_double
    assert "already been redeemed" in res_double
