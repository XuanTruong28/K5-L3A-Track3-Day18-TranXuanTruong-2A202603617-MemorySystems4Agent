from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any
from config import LabConfig, load_config
from memory_store import estimate_tokens, extract_profile_updates, offline_answer, provider_token_usage
from model_provider import build_chat_model, message_text


@dataclass
class SessionState:
    messages: list[dict[str, str]] = field(default_factory=list)
    token_usage: int = 0
    prompt_tokens_processed: int = 0


class BaselineAgent:
    """Deterministic within-thread control, with no filesystem memory."""

    def __init__(self, config: LabConfig | None = None, force_offline: bool = False) -> None:
        self.config = config or load_config()
        self.force_offline = force_offline
        self.sessions: dict[str, SessionState] = {}
        self.thread_owners: dict[str, str] = {}
        self.langchain_agent = None
        if self.config.live_mode and not self.force_offline:
            self.langchain_agent = self._maybe_build_langchain_agent()

    def reply(self, user_id: str, thread_id: str, message: str) -> dict[str, Any]:
        owner = self.thread_owners.get(thread_id)
        if owner is not None and owner != user_id:
            raise ValueError("Thread belongs to another user; use a new thread ID")
        self.thread_owners[thread_id] = user_id
        return self._reply_offline(thread_id, message)

    def token_usage(self, thread_id: str) -> int:
        state = self.sessions.get(thread_id)
        return state.token_usage if state else 0

    def prompt_token_usage(self, thread_id: str) -> int:
        state = self.sessions.get(thread_id)
        return state.prompt_tokens_processed if state else 0

    def compaction_count(self, thread_id: str) -> int:
        return 0

    def memory_file_size(self, user_id: str) -> int:
        return 0

    def _reply_offline(self, thread_id: str, message: str) -> dict[str, Any]:
        state = self.sessions.setdefault(thread_id, SessionState())
        state.messages.append({"role": "user", "content": message})
        prompt_tokens = sum(estimate_tokens(item["content"]) for item in state.messages)
        facts = {}
        for item in state.messages:
            if item["role"] == "user":
                facts.update(extract_profile_updates(item["content"]))
        model_reply = self.langchain_agent.invoke(state.messages) if self.langchain_agent is not None else None
        response = message_text(model_reply) if self.langchain_agent is not None else offline_answer(message, facts)
        if self.langchain_agent is not None and not response.strip():
            raise ValueError("Live provider returned an empty response")
        state.messages.append({"role": "assistant", "content": response})
        state.token_usage += estimate_tokens(message) + estimate_tokens(response)
        state.prompt_tokens_processed += prompt_tokens
        return {"response": response, "prompt_tokens": prompt_tokens,
                "mode": "live" if self.langchain_agent is not None else "offline",
                "provider_usage": provider_token_usage(model_reply)}

    def _maybe_build_langchain_agent(self):
        return build_chat_model(self.config.model)
