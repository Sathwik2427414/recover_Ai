"""
LLM client interface and implementations - SPEC.md section 4.
All LLM calls use structured (JSON schema) output validated by Pydantic.
No free-text parsing allowed.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any, Type, TypeVar

from pydantic import BaseModel

T = TypeVar("T", bound=BaseModel)


class LLMClient(ABC):
    """Abstract LLM interface. All implementations return Pydantic models."""

    @abstractmethod
    async def complete(
        self,
        system: str,
        user: str,
        schema: Type[T],
        temperature: float = 0.0,
    ) -> T:
        """
        Call the LLM with a system + user prompt.
        Returns an instance of `schema` validated from the JSON response.
        """


class FakeLLMClient(LLMClient):
    """
    Deterministic fake for unit tests.
    Returns the `default` value registered for each schema type.
    Call `register(SchemaClass, instance)` before use.
    """

    def __init__(self) -> None:
        self._responses: dict[Type, Any] = {}

    def register(self, schema: Type[T], response: T) -> "FakeLLMClient":
        self._responses[schema] = response
        return self

    async def complete(
        self,
        system: str,
        user: str,
        schema: Type[T],
        temperature: float = 0.0,
    ) -> T:
        if schema in self._responses:
            return self._responses[schema]
        # Try to build an instance with defaults
        try:
            return schema()
        except Exception as exc:
            raise ValueError(
                f"FakeLLMClient has no registered response for {schema.__name__}. "
                f"Call client.register({schema.__name__}, ...) first."
            ) from exc


class DemoLLMClient(LLMClient):
    """
    Deterministic, structured-output LLM fallback used in DEMO_MODE when no
    external LLM API key is configured. Still validates against the exact
    Pydantic schema passed in — no free-text parsing.
    """

    async def complete(
        self,
        system: str,
        user: str,
        schema: Type[T],
        temperature: float = 0.0,
    ) -> T:
        import json  # noqa: PLC0415
        import re  # noqa: PLC0415

        name = schema.__name__

        if name == "IntentOutput":
            return self._intent(user, schema)
        if name == "SupervisorOutput":
            return self._supervisor(system, user, schema)
        if name == "ActionPlan":
            return self._action(user, schema, re)
        if name == "ComposerOutput":
            return self._composer(user, schema, json, re)

        return schema()

    def _intent(self, user: str, schema: Type[T]) -> T:
        low = user.lower()
        intents: list[str] = []
        if any(k in low for k in ("order", "track", "delivery", "shipped", "package", "arrive")):
            intents.append("order_status")
        if any(k in low for k in ("track", "tracking", "where is my package", "where's my package")):
            intents.append("tracking_inquiry")
        if any(k in low for k in ("cancel",)):
            intents.append("cancel_request")
        if any(k in low for k in ("address", "deliver to", "ship to")):
            intents.append("address_change")
        if any(k in low for k in ("payment", "pay", "charged", "deducted", "transaction", "upi", "card")):
            intents.append("payment_status")
        if any(k in low for k in ("refund", "money back")):
            intents.append("refund_inquiry")
        if any(k in low for k in ("return", "exchange", "replace", "damaged", "defective")):
            intents.append("return_request")
        if any(k in low for k in ("ticket", "raise a complaint", "file a complaint")):
            intents.append("complaint")
        if any(k in low for k in ("human", "agent", "supervisor", "manager", "person", "representative")):
            intents.append("escalation_request")
        if any(k in low for k in ("warranty", "policy", "manual", "setup", "charge", "wi-fi", "wifi", "shipping", "device", "screen", "battery")):
            intents.append("product_question")
        if not intents:
            intents = ["other"]

        sensitive = any(k in low for k in ("lawyer", "legal", "sue", "court", "police", "fraud", "scam", "media", "consumer forum", "threat"))
        frustrated = any(k in low for k in ("angry", "furious", "ridiculous", "unacceptable", "worst", "terrible", "frustrated", "days!"))
        urgent = sensitive or frustrated or any(k in low for k in ("urgent", "asap", "immediately", "now"))

        return schema.model_validate({
            "intents": intents[:3],
            "urgency": "urgent" if sensitive else ("high" if urgent else "normal"),
            "sentiment": "frustrated" if frustrated else ("negative" if sensitive else "neutral"),
            "sensitive": sensitive,
        })

    @staticmethod
    def _extract_ids(text: str, re_mod: Any) -> tuple[str | None, str | None, str | None]:
        """Extract explicit order/payment/refund identifiers without matching English words."""
        ord_m = re_mod.search(r"\b(ORD[-#]\w+|ORD\d+\w*)\b", text, re_mod.I)
        pay_m = re_mod.search(r"\b(PAY[-#]\w+|PAY\d+\w*)\b", text, re_mod.I)
        rfd_m = re_mod.search(r"\b(RFD[-#]\w+|RFD\d+\w*)\b", text, re_mod.I)
        order_id = ord_m.group(1).upper().replace("#", "-") if ord_m else None
        payment_id = pay_m.group(1).upper().replace("#", "-") if pay_m else None
        refund_id = rfd_m.group(1).upper().replace("#", "-") if rfd_m else None
        return order_id, payment_id, refund_id

    def _supervisor(self, system: str, user: str, schema: Type[T]) -> T:
        import re  # noqa: PLC0415
        low = user.lower()

        # Pass 2 review
        if "draft reply:" in low:
            if "tool calls: 0 successful" in low and "failed" in low and "not found)" not in low:
                return schema.model_validate({
                    "plan": "escalate",
                    "escalate_reason": "Business tool unavailable",
                })
            return schema.model_validate({"plan": "answer"})

        # Pass 1 planning
        if "sensitive: true" in low or any(k in low for k in ("human", "supervisor", "manager", "real person", "speak to someone", "talk to someone", "escalate", "live agent", "support agent")):
            return schema.model_validate({
                "plan": "escalate",
                "escalate_reason": "Customer requested human specialist or raised a sensitive issue",
            })

        order_id, payment_id, refund_id = self._extract_ids(user, re)
        wants_ticket = any(k in low for k in ("create a ticket", "open a ticket", "raise a ticket", "create ticket", "open ticket"))
        wants_action = any(k in low for k in (
            "refund", "cancel", "address", "track", "tracking",
            "where is my package", "where's my package",
        ))

        if order_id or payment_id or refund_id or wants_ticket:
            return schema.model_validate({"plan": "tool"})

        if wants_action:
            return schema.model_validate({
                "plan": "clarify",
                "clarifying_question": "your order ID (for example ORD-20001)",
            })

        if any(k in low for k in ("'order_status'", "'payment_status'")) and not any(
            k in low for k in ("policy", "how do i", "what payment methods", "when will", "shipping")
        ):
            return schema.model_validate({
                "plan": "clarify",
                "clarifying_question": "your order ID (for example ORD-20001) or payment ID (for example PAY-1001)",
            })

        return schema.model_validate({"plan": "answer"})

    def _action(self, user: str, schema: Type[T], re_mod: Any) -> T:
        low = user.lower()
        order_id, payment_id, refund_id = self._extract_ids(user, re_mod)

        m_msg = re_mod.search(r"Message:\s*'(.*?)'\nUrgency:", user, re_mod.S)
        raw_msg = m_msg.group(1) if m_msg else user

        if any(k in low for k in ("create a ticket", "open a ticket", "raise a ticket", "create ticket", "open ticket")):
            return schema.model_validate({
                "tool": "create_ticket",
                "order_id": order_id,
                "ticket_subject": "Customer support request",
                "ticket_category": "payment" if "payment" in low or "refund" in low else "shipping",
                "ticket_priority": "high" if "urgent" in low else "normal",
                "ticket_body": raw_msg,
            })

        if order_id and any(k in low for k in ("cancel",)):
            return schema.model_validate({
                "tool": "cancel_order",
                "order_id": order_id,
                "reason": raw_msg,
            })

        if order_id and any(k in low for k in ("address", "deliver to", "ship to")):
            m_addr = re_mod.search(r"to\s+([^,\n]+),\s*([^,\n]+?)[,\s]+(\d{6})", raw_msg, re_mod.I)
            if m_addr:
                return schema.model_validate({
                    "tool": "update_shipping_address",
                    "order_id": order_id,
                    "address_line1": m_addr.group(1).strip(),
                    "address_city": m_addr.group(2).strip(),
                    "address_state": "",
                    "address_postal_code": m_addr.group(3),
                    "address_country": "IN",
                })
            return schema.model_validate({"tool": "none"})

        wants_refund_status = any(k in low for k in ("refund status", "status of my refund", "where is my refund", "refund pending", "refund not received", "refund stuck"))
        if refund_id or (order_id and wants_refund_status):
            return schema.model_validate({
                "tool": "get_refund_status",
                "refund_id": refund_id,
                "order_id": order_id,
            })

        if order_id and any(k in low for k in ("refund", "money back")):
            return schema.model_validate({
                "tool": "create_refund",
                "order_id": order_id,
                "reason": raw_msg,
            })

        if order_id and any(k in low for k in ("track", "tracking", "where is my package", "where's my package")):
            return schema.model_validate({
                "tool": "get_shipment_tracking",
                "order_id": order_id,
            })

        if payment_id or (order_id and any(k in low for k in ("payment", "paid", "charge"))):
            return schema.model_validate({
                "tool": "get_payment_status",
                "payment_id": payment_id,
                "order_id": order_id,
            })

        if order_id:
            return schema.model_validate({
                "tool": "get_order_status",
                "order_id": order_id,
            })

        return schema.model_validate({"tool": "none"})

    def _composer(self, user: str, schema: Type[T], json_mod: Any, re_mod: Any) -> T:
        from app.guards.templates import NOT_FOUND_TEMPLATE  # noqa: PLC0415

        msg_part = ""
        m_msg = re_mod.search(r"Customer message:\s*'(.*?)'", user, re_mod.S)
        if m_msg:
            msg_part = m_msg.group(1).lower()

        fact_part = user.split("Fact sheet:\n", 1)[-1] if "Fact sheet:\n" in user else ""

        parts: list[str] = []

        # Grounded tool results
        for line in fact_part.splitlines():
            if line.startswith("Tool result: "):
                raw_json = line[len("Tool result: "):]
                try:
                    data = json_mod.loads(raw_json)
                    if "refund_id" in data:
                        eta_txt = (
                            f" The expected completion date is {data['eta_date']}."
                            if data.get("eta_date") else ""
                        )
                        approval_txt = (
                            " This amount exceeds the auto-approval limit, so it has been sent for human review."
                            if data.get("requires_approval") else ""
                        )
                        parts.append(
                            f"Refund {data['refund_id']} for order {data.get('order_id', '')} "
                            f"is currently '{data.get('status', 'unknown')}' for INR {data.get('amount', '')}.{eta_txt}{approval_txt}"
                        )
                    elif data.get("address_updated"):
                        addr = data.get("shipping_address") or {}
                        parts.append(
                            f"The shipping address for order {data.get('order_id', '')} has been updated to "
                            f"{addr.get('line1', '')}, {addr.get('city', '')}, {addr.get('state', '')} {addr.get('postal_code', '')}."
                        )
                    elif data.get("cancelled"):
                        parts.append(
                            f"Order {data.get('order_id', '')} has been cancelled. Reason: {data.get('cancel_reason', 'customer request')}."
                        )
                    elif "events" in data:
                        event_bits = [
                            f"{e.get('status', '')} at {e.get('location', '')} ({e.get('timestamp', '')})"
                            for e in data.get("events", [])
                        ]
                        event_txt = "; ".join(event_bits) if event_bits else "no tracking events yet"
                        parts.append(
                            f"Order {data.get('order_id', '')} is currently '{data.get('status', 'unknown')}'. "
                            f"Carrier: {data.get('carrier') or 'not assigned'}, tracking ID: {data.get('tracking_id') or 'not available'}. "
                            f"Recent events: {event_txt}."
                        )
                    elif "order_id" in data and "items" in data:
                        eta_txt = f" Estimated delivery is {data['eta']}." if data.get("eta") else ""
                        trk_txt = (
                            f" Carrier: {data['carrier']}, tracking ID: {data['tracking_id']}."
                            if data.get("tracking_id")
                            else ""
                        )
                        parts.append(
                            f"Order {data['order_id']} currently has status '{data.get('status', 'unknown')}'.{eta_txt}{trk_txt}"
                        )
                    elif "payment_id" in data:
                        parts.append(
                            f"Payment {data['payment_id']} for amount INR {data.get('amount', '')} has status '{data.get('status', 'unknown')}'."
                        )
                    elif "ticket_id" in data:
                        parts.append(
                            f"Support ticket {data['ticket_id']} has been created with status '{data.get('status', 'open')}'."
                        )
                except Exception:
                    parts.append("I checked your account details as requested.")
            elif line.startswith("Tool failed: "):
                err = line[len("Tool failed: "):]
                parts.append(f"I checked our records, but could not complete the lookup ({err}).")

        # Grounded KB passages
        kb_lines = [l.strip() for l in fact_part.splitlines() if l.strip().startswith("[")]
        if kb_lines:
            clean_passages = []
            for kl in kb_lines[:2]:
                clean_passages.append(kl)
            parts.append("Based on our documentation:\n" + "\n".join(clean_passages))

        if parts:
            return schema.model_validate({"reply": "\n\n".join(parts)})

        if any(g in msg_part for g in ("hello", "hi", "hey", "good morning", "good evening", "thanks", "thank you")):
            return schema.model_validate({
                "reply": "Hello! I'm ResolveAI Support. I can help check order status, payment or refund details, product troubleshooting, or store policies. How can I help you today?"
            })

        return schema.model_validate({"reply": NOT_FOUND_TEMPLATE})


# ---------------------------------------------------------------------------
# Singleton getter — overridden at startup and in tests
# ---------------------------------------------------------------------------
_client: LLMClient | None = None


def get_llm_client() -> LLMClient:
    global _client
    if _client is None:
        _client = _build_real_client()
    return _client


def set_llm_client(client: LLMClient) -> None:
    global _client
    _client = client


def _build_real_client() -> LLMClient:
    import importlib.util  # noqa: PLC0415
    from app.config import settings  # noqa: PLC0415

    api_key = (settings.LLM_API_KEY or "").strip()
    if settings.DEMO_MODE and (not api_key or api_key == "your-llm-api-key-here"):
        return DemoLLMClient()

    provider = settings.LLM_PROVIDER
    if provider == "gemini":
        if importlib.util.find_spec("google.generativeai") is None and settings.DEMO_MODE:
            return DemoLLMClient()
        return _GeminiClient()
    elif provider == "openai" or provider == "groq":
        if importlib.util.find_spec("openai") is None and settings.DEMO_MODE:
            return DemoLLMClient()
        return _OpenAIClient()
    elif provider == "anthropic":
        if importlib.util.find_spec("anthropic") is None and settings.DEMO_MODE:
            return DemoLLMClient()
        return _AnthropicClient()
    raise ValueError(f"Unknown LLM_PROVIDER: {provider}")


# ---------------------------------------------------------------------------
# Real implementations (lazy imports — not needed in unit tests)
# ---------------------------------------------------------------------------

class _GeminiClient(LLMClient):
    async def complete(self, system: str, user: str, schema: Type[T], temperature: float = 0.0) -> T:
        import json  # noqa: PLC0415
        import google.generativeai as genai  # noqa: PLC0415
        from app.config import settings  # noqa: PLC0415

        genai.configure(api_key=settings.LLM_API_KEY)
        model = genai.GenerativeModel(
            model_name=settings.LLM_MODEL_FAST,
            generation_config=genai.GenerationConfig(
                response_mime_type="application/json",
                response_schema=schema.model_json_schema(),
                temperature=temperature,
            ),
            system_instruction=system,
        )
        resp = model.generate_content(user)
        data = json.loads(resp.text)
        return schema.model_validate(data)


def _openai_base_url() -> str:
    from app.config import settings  # noqa: PLC0415

    if settings.LLM_BASE_URL:
        return settings.LLM_BASE_URL
    if settings.LLM_PROVIDER == "groq":
        return "https://api.groq.com/openai/v1"
    return ""


class _OpenAIClient(LLMClient):
    async def complete(self, system: str, user: str, schema: Type[T], temperature: float = 0.0) -> T:
        import json  # noqa: PLC0415
        from openai import AsyncOpenAI  # noqa: PLC0415
        from app.config import settings  # noqa: PLC0415

        client = AsyncOpenAI(api_key=settings.LLM_API_KEY, base_url=_openai_base_url() or None)
        system = (
            system
            + "\nReturn only a JSON object that validates against this JSON schema: "
            + json.dumps(schema.model_json_schema())
        )
        resp = await client.chat.completions.create(
            model=settings.LLM_MODEL_FAST,
            messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
            response_format={"type": "json_object"},
            temperature=temperature,
        )
        data = json.loads(resp.choices[0].message.content)
        return schema.model_validate(data)


class _AnthropicClient(LLMClient):
    async def complete(self, system: str, user: str, schema: Type[T], temperature: float = 0.0) -> T:
        import json  # noqa: PLC0415
        import anthropic  # noqa: PLC0415
        from app.config import settings  # noqa: PLC0415

        client = anthropic.AsyncAnthropic(api_key=settings.LLM_API_KEY)
        resp = await client.messages.create(
            model=settings.LLM_MODEL_FAST,
            max_tokens=1024,
            system=system,
            messages=[{"role": "user", "content": user}],
        )
        data = json.loads(resp.content[0].text)
        return schema.model_validate(data)
