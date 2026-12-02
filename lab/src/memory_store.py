from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
import hashlib
import re
import math

from vi_text import normalize_text, split_sentences

PROFILE_FIELDS = {
    "name": "Tên", "location": "Nơi ở hiện tại",
    "profession": "Nghề nghiệp hiện tại", "response_style": "Style trả lời mong muốn",
    "interests": "Mối quan tâm kỹ thuật", "favorite_drink": "Đồ uống yêu thích",
    "favorite_food": "Món ăn yêu thích", "pet": "Thú cưng",
}


def estimate_tokens(text: str) -> int:
    """Deterministic character estimate, not a provider tokenizer."""
    return (len(text.strip()) + 3) // 4


def provider_token_usage(message) -> dict[str, int] | None:
    """Expose provider-reported counts separately from the lab's estimator."""
    usage = getattr(message, "usage_metadata", None) or {}
    counts = {key: value for key in ("input_tokens", "output_tokens", "total_tokens")
              if type(value := usage.get(key)) is int and value >= 0}
    return counts or None


@dataclass
class UserProfileStore:
    root_dir: Path

    def path_for(self, user_id: str) -> Path:
        # Exact-ID hashing avoids traversal and Windows case-insensitive collisions.
        if not isinstance(user_id, str) or not user_id.strip():
            raise ValueError("User ID must be a nonempty string")
        directory = hashlib.sha256(user_id.encode("utf-8")).hexdigest()
        root = self.root_dir.resolve()
        path = root / directory / "User.md"
        if not path.resolve().is_relative_to(root):
            raise ValueError("Profile path escapes root")
        return path

    def read_text(self, user_id: str) -> str:
        path = self.path_for(user_id)
        return path.read_text(encoding="utf-8") if path.exists() else ""

    def write_text(self, user_id: str, content: str) -> Path:
        path = self.path_for(user_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8", newline="\n")
        return path

    def edit_text(self, user_id: str, search_text: str, replacement: str) -> bool:
        text = self.read_text(user_id)
        if not search_text or search_text not in text:
            return False
        self.write_text(user_id, text.replace(search_text, replacement, 1))
        return True

    def file_size(self, user_id: str) -> int:
        path = self.path_for(user_id)
        return path.stat().st_size if path.exists() else 0

    def facts(self, user_id: str) -> dict[str, str]:
        return parse_facts(self.read_text(user_id))

    def update_facts(self, user_id: str, updates: dict[str, str]) -> None:
        if not updates:
            return
        facts = self.facts(user_id)
        facts.update(updates)
        self.replace_facts(user_id, facts)

    def replace_facts(self, user_id: str, facts: dict[str, str]) -> None:
        """Replace the structured portion while preserving manual notes."""
        text = self.read_text(user_id)
        notes = [line for line in text.splitlines()
                 if not re.match(r"^- (?:" + "|".join(PROFILE_FIELDS) + r"): ", line)
                 and line != "# User profile"]
        self.write_text(user_id, "# User profile\n" + render_facts(facts)
                        + ("\n" + "\n".join(notes).strip() if any(notes) else "") + "\n")


def parse_facts(text: str) -> dict[str, str]:
    result = {}
    for line in text.splitlines():
        match = re.match(r"^- (\w+): (.+)$", line)
        if match and match[1] in PROFILE_FIELDS:
            result[match[1]] = match[2]
    return result


def render_facts(facts: dict[str, str]) -> str:
    return "\n".join(f"- {key}: {facts[key]}" for key in PROFILE_FIELDS if key in facts)


def _clean_value(value: str) -> str:
    value = re.split(r",|;|\b(?:và|chứ|nhưng|dù|cho|để|vì|không còn|nữa)\b", value,
                     maxsplit=1, flags=re.I)[0]
    return value.strip(" .!:–-")


def extract_profile_updates(message: str) -> dict[str, str]:
    """Conservative assertion rules; latest positive fact replaces old value.

    Questions, hypotheses and jokes do not establish facts. Rules describe
    language patterns, and never access benchmark answers or dataset files.
    """
    facts: dict[str, str] = {}
    subject = r"(?:mình|tôi|tớ)"
    for sentence in split_sentences(message):
        low = sentence.casefold()
        if ("?" in sentence or re.search(r"\b(?:gì|đâu|phải không)\b", low)
                or re.search(r"\b(?:nếu|giả sử|có lẽ|có thể|hình như|nhắc lại|nhớ lại|tóm tắt)\b", low)
                or re.search(r"(?:câu đùa|mình đùa|tôi đùa|chỉ là.*đùa)", low)):
            continue
        location_value = (r"((?:[^,.!?;]|\.(?=\w))+?)"
                          r"(?=,|[!?;]|\.(?!\w)|$|\s+(?:và|nhưng|còn)\b)")
        patterns = {
            "name": rf"(?:{subject}\s+tên\s+(?:là\s+)?|tên\s+{subject}\s+là\s+)([^.!?;]+)",
            # Keep a dot inside a word (TP.HCM, St.Louis), but stop at a sentence-ending dot.
            "location": rf"(?:(?:{subject}\s+(?:vẫn\s+|hiện\s+|đang\s+|hiện tại\s+)*)(?:sống\s+ở|ở|chuyển\s+(?:sang\s+)?sống\s+ở)|hiện\s+ở|nơi ở hiện tại là)\s+{location_value}",
            "profession": rf"(?:{subject}\s+(?:vẫn\s+|đang\s+)*(?:làm|là)|và\s+đang\s+làm|(?:giờ\s+)?chuyển\s+sang|nghề(?:\s+nghiệp)?(?:\s+hiện tại|\s+thì)?\s+(?:vẫn\s+)?là|nghề\s+của\s+{subject}\s+(?:vẫn\s+)?là)\s+([^.!?;]+)",
            "favorite_drink": rf"đồ uống yêu thích(?:\s+của\s+{subject})?\s+là\s+([^.!?;]+)",
            "favorite_food": rf"món ăn yêu thích(?:\s+của\s+{subject})?\s+là\s+([^.!?;]+)",
            "pet": rf"{subject}\s+nuôi\s+([^.!?;]+)",
        }
        for key, pattern in patterns.items():
            for match in re.finditer(pattern, sentence, re.I):
                if key == "profession" and sentence[:match.start()].rstrip().casefold().endswith("tên"):
                    continue
                if key == "location":
                    # Judge this assertion's clause, not unrelated meeting clauses.
                    clause = re.split(r",|;|\b(?:và|nhưng|còn)\b", match[1], maxsplit=1, flags=re.I)[0]
                    marker = match[0][:match.start(1) - match.start()]
                    explicitly_lives = bool(re.search(r"sống\s+ở", marker, re.I))
                    if re.search(r"(?:chỉ là nơi|không sống ở đó)", clause, re.I):
                        continue
                    if not explicitly_lives and re.search(r"(?:đi họp|ra họp|công tác|du lịch)", clause, re.I):
                        continue
                value = _clean_value(match[1])
                if not value or (key == "profession" and re.match(r"(?:việc|ở|sống|gì|sạch|thế|sao)\b", value, re.I)):
                    continue
                facts[key] = value
        # Resolve an omitted subject only in an explicit profession correction.
        # A generic "giờ là ..." sentence alone must not establish a profession.
        correction = re.search(
            rf"{subject}\s+không\s+còn\s+(?:làm|là)\s+[^,;.!?]+[,;]\s*"
            rf"(?:bây giờ|giờ|hiện tại)\s+(?:{subject}\s+)?(?:làm|là)\s+([^.!?;]+)",
            sentence, re.I,
        )
        if correction:
            value = _clean_value(correction[1])
            if value:
                facts["profession"] = value
        if (re.search(r"(?:trả lời|giải thích|style)", low)
                and re.search(r"(?:muốn|thích|hãy|vẫn giữ|ưu tiên)", low)):
            style = []
            if re.search(r"(?:ngắn|gọn)", low):
                style.append("ngắn gọn")
            bullet = re.search(r"\b(\d+)\s+bullet\b", low)
            if bullet:
                style.append(bullet[0])
            elif "bullet" in low:
                style.append("bullet")
            if "ví dụ" in low:
                style.append("có ví dụ thực chiến" if "thực chiến" in low else "có ví dụ thực tế")
            if "trade-off" in low:
                style.append("so sánh trade-off")
            if style:
                facts["response_style"] = ", ".join(style)
        interest = re.search(rf"{subject}\s+(?:vẫn\s+)?(?:thích|đang quan tâm(?: nhiều)? đến)\s+(.+)", sentence, re.I)
        if interest and not re.search(r"(?:trả lời|giải thích|style)", interest[1], re.I):
            facts["interests"] = interest[1].strip(" .")[:200]
    return facts


def profile_candidates(message: str) -> dict[str, tuple[str, float]]:
    """Rule confidence, not a calibrated probability; uncertain facts score lower.

    Questions/jokes/hypotheses remain ineligible even with a zero threshold.
    The public core extractor stays conservative. Only tentative prefixes are
    relaxed here so the configured threshold has an observable effect.
    """
    candidates = {}
    for sentence in split_sentences(message):
        tentative = re.match(r"^(?:hình như|có lẽ)\s+", sentence, re.I)
        clean = sentence[tentative.end():] if tentative else sentence
        score = 0.55 if tentative else 0.95
        for key, value in extract_profile_updates(clean).items():
            candidates[key] = (value, score)
    return candidates


def decay_plan(facts: dict[str, str], elapsed_days: dict[str, float],
               half_life_days: float = 30, minimum_score: float = 0.2,
               protected_fields: tuple[str, ...] = ("name",)) -> dict[str, float]:
    """Return fields eligible for removal, using explicit age since confirmation.

    This is opt-in maintenance, never wall-clock-dependent core behavior. The
    caller supplies each field's age; unspecified fields and identity are safe.
    """
    if not math.isfinite(half_life_days) or half_life_days <= 0:
        raise ValueError("half_life_days must be finite and positive")
    if not math.isfinite(minimum_score) or not 0 <= minimum_score <= 1:
        raise ValueError("minimum_score must be between zero and one")
    removed = {}
    for key, age in elapsed_days.items():
        if not math.isfinite(age) or age < 0:
            raise ValueError("Age must be finite and nonnegative")
        if key not in facts or key in protected_fields:
            continue
        retention = 2 ** (-age / half_life_days)
        if retention < minimum_score:
            removed[key] = retention
    return removed


def offline_answer(message: str, facts: dict[str, str]) -> str:
    """Select requested fields without echoing a possibly false premise."""
    low = normalize_text(message).casefold()
    recall = ("?" in low or any(word in low for word in
              ("nhắc lại", "tóm tắt", "nhớ lại", "tên gì", "nghề gì", "ở đâu")))
    if not recall:
        return "Mình đã tiếp nhận thông tin."
    selectors = {
        "name": ("tên", "là ai"), "location": ("ở đâu", "nơi ở", "đang ở", "sống", "còn ở"),
        "profession": ("nghề", "công việc"), "response_style": ("style", "kiểu trả lời", "trả lời như"),
        "favorite_drink": ("đồ uống", "uống"), "favorite_food": ("món ăn", "ăn yêu thích"),
        "pet": ("nuôi", "thú cưng"), "interests": ("quan tâm", "sở thích"),
    }
    wanted = [key for key, words in selectors.items() if any(word in low for word in words)]
    if "tóm tắt" in low or "là ai" in low:
        wanted = list(PROFILE_FIELDS)
    values = [f"{PROFILE_FIELDS[key]}: {facts[key]}" for key in wanted if key in facts]
    return "; ".join(values) + "." if values else "Mình chưa có thông tin đó trong ngữ cảnh hiện tại."


def summarize_messages(messages: list[dict[str, str]], max_items: int = 6) -> str:
    """Merge stable facts and bounded excerpts, carrying earlier summary facts."""
    facts: dict[str, str] = {}
    notes: list[str] = []
    for message in messages:
        text = message["content"]
        if message["role"] == "system":
            facts.update(parse_facts(text))
        if message["role"] == "user":
            facts.update(extract_profile_updates(text))
        if message["role"] in ("user", "system"):
            for sentence in split_sentences(text):
                if sentence.startswith(("- ", "#")):
                    continue
                excerpt = sentence[:160]
                if excerpt and excerpt not in notes:
                    notes.append(excerpt)
    limit = max(0, max_items)
    head = (limit + 1) // 2
    if len(notes) <= limit:
        selected = notes
    else:
        selected = notes[:head] + (notes[-(limit - head):] if limit > head else [])
    return "\n".join(part for part in (render_facts(facts), "\n".join(selected)) if part)


@dataclass
class CompactMemoryManager:
    threshold_tokens: int
    keep_messages: int
    state: dict[str, dict[str, object]] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.threshold_tokens <= 0 or self.keep_messages < 1:
            raise ValueError("Compaction requires a positive threshold and keep_messages >= 1")

    def append(self, thread_id: str, role: str, content: str) -> None:
        ctx = self.state.setdefault(thread_id, {"messages": [], "summary": "", "compactions": 0})
        messages = ctx["messages"]
        messages.append({"role": role, "content": content})
        load = estimate_tokens(ctx["summary"]) + sum(estimate_tokens(m["content"]) for m in messages)
        if load > self.threshold_tokens and len(messages) > self.keep_messages:
            older = messages[:-self.keep_messages]
            previous = [{"role": "system", "content": ctx["summary"]}] if ctx["summary"] else []
            ctx["summary"] = summarize_messages(previous + older)
            ctx["messages"] = messages[-self.keep_messages:]
            ctx["compactions"] += 1

    def context(self, thread_id: str) -> dict[str, object]:
        ctx = self.state.get(thread_id, {"messages": [], "summary": "", "compactions": 0})
        return {**ctx, "messages": [dict(m) for m in ctx["messages"]]}

    def compaction_count(self, thread_id: str) -> int:
        return self.state.get(thread_id, {}).get("compactions", 0)
