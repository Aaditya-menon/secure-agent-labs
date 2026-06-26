# STRIDE Threat Model Assessment: Shopping Assistant

This document outlines the systematic STRIDE threat modeling assessment conducted on the `shopping-assistant` codebase and architecture.

## 1. System Boundaries and Data Flows

```mermaid
graph TD
    User([Customer / Client])
    FastAPI[FastAPI App /run_sse]
    Agent[shopping_assistant Agent]
    Tool[redeem_discount_code tool]
    State[(In-memory State: Redeemed/Users)]

    User -->|Prompts / API requests| FastAPI
    FastAPI -->|Inference request| Agent
    Agent -->|Execute tool| Tool
    Tool <-->|Read/Write State| State
```

- **Entry Points**: 
  - FastAPI endpoints (`/apps/app/users/{user_id}/sessions`, `/run_sse`, and `/feedback`).
- **Core Processing**: 
  - `shopping_assistant` Agent using `CustomGemini` model wrapper.
- **Tools**: 
  - `redeem_discount_code(user_id, code)` tool.
- **Data Storage**: 
  - Global in-memory Python structures (`REDEEMED_DISCOUNTS`, `REGISTERED_USERS`).
  - Optional OpenTelemetry data logging to GCS.

---

## 2. STRIDE Threat Assessment

### 🕵️ Spoofing (Identity Spoofing)
* **Risk**: Users self-report their `user_id` to the agent to redeem discount codes.
* **Vulnerability**: There is no authentication check (e.g., verifying bearer tokens or session credentials) matching the user's connection to the claimed `user_id`. An attacker can claim to be any registered ID (e.g., `buyer99` or `shopper_jane`) to redeem codes on their behalf.
* **Mitigation**: Implement session authentication (OAuth 2.0 / JWT) at the FastAPI gateway and verify the user's authenticated identity before invoking the agent or passing parameters to the tool.

### 📝 Tampering (Data/State Manipulation)
* **Risk**: Concurrent users tampering with the global in-memory state.
* **Vulnerability**: `REDEEMED_DISCOUNTS` is a global in-memory `set()`. It is not thread-safe or database-backed. In a multi-user environment, users could exploit race conditions to double-redeem codes.
* **Mitigation**: Move the discount state to a database with transaction-level locking (e.g., Firestore or Cloud SQL) and utilize transactional integrity checks.

### 🚫 Repudiation (Non-Repudiation)
* **Risk**: Inability to audit transactions or state changes.
* **Vulnerability**: There is no persistent audit trail of discount code redemptions. If the server restarts, all in-memory redemption state is lost, making audits impossible.
* **Mitigation**: Log all redemptions to a secure, write-only persistent database or append-only audit log system (such as Google Cloud Logging with appropriate retention).

### 🔍 Information Disclosure (Data Leakage)
* **Risk**: Exposure of sensitive database contents or tokens.
* **Vulnerability**: 
  1. The `REGISTERED_USERS` list is hardcoded, leaking mock User IDs to anyone with repository access.
  2. The LLM has no prompt guardrails preventing it from listing all registered users if asked by a user.
  3. A mock API key (`AIzaSyD-mock-key-value-12345`) is hardcoded. Although a mock, hardcoding keys in `agent.py` can lead to accidental check-ins of real credentials.
* **Mitigation**:
  - Load the user registry from a secure backend database.
  - Implement system-level prompt guidelines/guardrails forbidding the agent from disclosing internal user lists.
  - Externalize all API keys/credentials to GCP Secret Manager or environment variables.

### 🛑 Denial of Service (DoS)
* **Risk**: Exhausting LLM quotas, CPU, or memory.
* **Vulnerability**: No rate-limiting is implemented on the `/run_sse` or `/feedback` endpoints. An attacker could flood the endpoints, running up Gemini API costs and exhausting backend resources.
* **Mitigation**: Implement middleware-based rate-limiting (e.g., slowapi or Nginx reverse proxy limits) on all API endpoints.

### 🔑 Elevation of Privilege (Privilege Abuse)
* **Risk**: Bypassing restrictions to perform privileged actions.
* **Vulnerability**: The agent is granted execution capabilities on the `redeem_discount_code` tool without fine-grained scoping. If additional tools (e.g., admin commands) are added, the lack of session validation could allow any standard customer session to trigger privileged tools via prompt injection.
* **Mitigation**: Restrict tool access based on user session roles (RBAC) and dynamically configure the agent's toolbelt based on the user's role before invocation.
