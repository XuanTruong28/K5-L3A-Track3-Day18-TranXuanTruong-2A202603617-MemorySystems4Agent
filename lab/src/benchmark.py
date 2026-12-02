from __future__ import annotations

from dataclasses import dataclass, replace
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any
import json
import unicodedata
import argparse
import time
from tabulate import tabulate
from agent_advanced import AdvancedAgent
from agent_baseline import BaselineAgent
from config import load_config


@dataclass
class BenchmarkRow:
    agent_name: str
    agent_tokens_only: int
    prompt_tokens_processed: int
    recall_score: float
    response_quality: float
    memory_growth_bytes: int
    compactions: int


def load_conversations(path: Path) -> list[dict[str, Any]]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, list):
        raise ValueError("Conversation dataset must be a JSON list")
    return data


def _normal(text: str) -> str:
    return unicodedata.normalize("NFC", text).casefold()


def recall_points(answer: str, expected: list[str]) -> float:
    if not expected:
        return 0.0
    normalized = _normal(answer)
    matches = sum(_normal(item) in normalized for item in expected)
    return 1.0 if matches == len(expected) else 0.5 if matches else 0.0


def heuristic_quality(answer: str, expected: list[str]) -> float:
    """5 * expected-substring coverage; proxy only, not semantic quality."""
    if not expected:
        return 0.0
    return 5.0 * sum(_normal(item) in _normal(answer) for item in expected) / len(expected)


def run_agent_benchmark(agent_name: str, agent, conversations: list[dict[str, Any]], config) -> BenchmarkRow:
    users = {conversation["user_id"] for conversation in conversations}
    before = sum(agent.memory_file_size(user) for user in users)
    threads: list[str] = []
    recalls: list[float] = []
    qualities: list[float] = []
    for index, conversation in enumerate(conversations):
        user = conversation["user_id"]
        thread = f"train:{index}"
        threads.append(thread)
        for message in conversation["turns"]:
            agent.reply(user, thread, message)
        for question_index, question in enumerate(conversation.get("recall_questions", [])):
            thread = f"recall:{index}:{question_index}"
            threads.append(thread)
            answer = agent.reply(user, thread, question["question"])["response"]
            recalls.append(recall_points(answer, question["expected_contains"]))
            qualities.append(heuristic_quality(answer, question["expected_contains"]))
    return BenchmarkRow(
        agent_name,
        sum(agent.token_usage(thread) for thread in threads),
        sum(agent.prompt_token_usage(thread) for thread in threads),
        sum(recalls) / len(recalls) if recalls else 0.0,
        sum(qualities) / len(qualities) if qualities else 0.0,
        sum(agent.memory_file_size(user) for user in users) - before,
        sum(agent.compaction_count(thread) for thread in threads),
    )


def format_rows(rows: list[BenchmarkRow]) -> str:
    return tabulate(
        [[r.agent_name, r.agent_tokens_only, r.prompt_tokens_processed, r.recall_score,
          r.response_quality, r.memory_growth_bytes, r.compactions] for r in rows],
        headers=["Agent", "Agent tokens only", "Prompt tokens processed", "Cross-session recall",
                 "Response quality", "Memory growth (bytes)", "Compactions"],
        tablefmt="github", floatfmt=".4f",
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Offline core benchmark or optional real-provider comparison")
    parser.add_argument("--live", action="store_true", help="Run a small synthetic offline/live comparison")
    parser.add_argument("--output", type=Path, help="Optional live trace JSON; no credentials are written")
    args = parser.parse_args()
    config = load_config(Path(__file__).resolve().parents[2])
    if args.live:
        run_live_comparison(config, args.output)
        return
    for title, filename in (("Standard benchmark", "conversations.json"),
                            ("Long-context stress benchmark", "advanced_long_context.json")):
        conversations = load_conversations(config.data_dir / filename)
        with TemporaryDirectory(prefix="memory-lab-") as state:
            suite_config = replace(config, state_dir=Path(state), live_mode=False)
            rows = [run_agent_benchmark(name, agent_class(suite_config, force_offline=True),
                                        conversations, suite_config)
                    for name, agent_class in (("Baseline", BaselineAgent), ("Advanced", AdvancedAgent))]
            print(title)
            print(f"Conversations: {len(conversations)}; training turns: "
                  f"{sum(len(c['turns']) for c in conversations)}; recall questions: "
                  f"{sum(len(c.get('recall_questions', [])) for c in conversations)}")
            print(format_rows(rows))
            print()


def run_live_comparison(config, output_path: Path | None = None) -> dict[str, Any]:
    """Use a genuinely configured provider; never substitute offline or a fake.

    The small synthetic suite bounds runtime/cost; the core datasets and their
    default command remain unchanged. Actual responses and usage are recorded.
    """
    if not config.live_mode:
        raise ValueError("--live requires an explicitly configured provider and LAB_FORCE_OFFLINE=0")
    conversations = [{
        "id": "live-demo", "user_id": "synthetic-demo",
        "turns": [
            "Mình tên là Thanh Vân. Mình đang sống ở Cần Thơ. Mình làm kỹ sư dữ liệu.",
            "Mình muốn bạn trả lời ngắn gọn, có ví dụ thực tế.",
            "Mình không còn ở Cần Thơ, giờ mình chuyển sang sống ở Quy Nhơn.",
            "Thông tin kỹ thuật dùng để kiểm tra nén lịch sử và chi phí ngữ cảnh. " * 12,
        ],
        "recall_questions": [
            {"question": "Tên mình và nơi mình đang sống là gì?", "expected_contains": ["Thanh Vân", "Quy Nhơn"]},
            {"question": "Hiện tại mình làm nghề gì và style trả lời mình thích?",
             "expected_contains": ["kỹ sư dữ liệu", "ngắn gọn"]},
        ],
    }]

    class RecordedAgent:
        def __init__(self, agent, label):
            self.agent, self.label, self.trace = agent, label, []

        def __getattr__(self, name):
            return getattr(self.agent, name)

        def reply(self, user_id, thread_id, message):
            start = time.perf_counter()
            result = self.agent.reply(user_id, thread_id, message)
            self.trace.append({"user_id": user_id, "thread_id": thread_id, "message": message,
                               "response": result["response"], "mode": result["mode"],
                               "estimated_prompt_tokens": result["prompt_tokens"],
                               "provider_usage": result.get("provider_usage"),
                               "elapsed_seconds": round(time.perf_counter() - start, 4)})
            print(f"{self.label}: turn {len(self.trace)} completed", flush=True)
            return result

    rows, runs = [], []
    for mode in ("offline", "live"):
        for name, agent_class in (("Baseline", BaselineAgent), ("Advanced", AdvancedAgent)):
            with TemporaryDirectory(prefix="memory-live-") as state:
                suite_config = replace(config, state_dir=Path(state), compact_threshold_tokens=180,
                                       compact_keep_messages=2)
                agent = agent_class(suite_config, force_offline=(mode == "offline"))
                if mode == "live":
                    # Bound generated output and retries for a reviewable local/paid demo.
                    agent.langchain_agent = agent.langchain_agent.bind(max_tokens=160)
                recorder = RecordedAgent(agent, f"{mode}/{name}")
                row = run_agent_benchmark(f"{mode}/{name}", recorder, conversations, suite_config)
                rows.append(row)
                usage = {key: sum((turn["provider_usage"] or {}).get(key, 0) for turn in recorder.trace)
                         for key in ("input_tokens", "output_tokens", "total_tokens")}
                runs.append({"agent": row.agent_name, "row": vars(row), "turns": recorder.trace,
                             "provider_usage": usage,
                             "elapsed_seconds": round(sum(t["elapsed_seconds"] for t in recorder.trace), 4)})
    result = {"provider": config.model.provider, "model": config.model.model_name,
              "scope": "Synthetic suite: 4 training turns and 2 fresh-thread recalls per agent/mode",
              "estimator": "ceil(len(text.strip())/4); provider usage recorded separately",
              "cost_note": "No price assumed. For local inference no hosted API charge; electricity/hardware not measured.",
              "runs": runs}
    if output_path:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    print("Synthetic offline/live comparison (not the two mandatory offline suites)")
    print(format_rows(rows))
    for run in runs:
        print(run["agent"], "provider_usage=", run["provider_usage"], "elapsed_seconds=", run["elapsed_seconds"])
    return result


if __name__ == "__main__":
    main()
