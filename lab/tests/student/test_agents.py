from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from agent_advanced import AdvancedAgent
from agent_baseline import BaselineAgent
from config import load_config
from memory_store import CompactMemoryManager, UserProfileStore


def make_config(tmp_path: Path):
    return replace(load_config(tmp_path), state_dir=tmp_path / "state",
                   compact_threshold_tokens=100, compact_keep_messages=2, live_mode=False)


def test_user_markdown_read_write_edit(tmp_path: Path) -> None:
    store = UserProfileStore(tmp_path / "profiles")
    assert store.read_text("student") == ""
    path = store.write_text("student", "Cần Thơ và Cần Thơ")
    assert path.name == "User.md"
    assert store.edit_text("student", "Cần Thơ", "Quy Nhơn")
    assert UserProfileStore(store.root_dir).read_text("student") == "Quy Nhơn và Cần Thơ"
    assert not store.edit_text("student", "không tồn tại", "khác")
    store.write_text("Student", "người khác")
    assert store.read_text("student") == "Quy Nhơn và Cần Thơ"
    assert store.file_size("student") == len("Quy Nhơn và Cần Thơ".encode("utf-8"))


def test_compact_trigger(tmp_path: Path) -> None:
    manager = CompactMemoryManager(100, 2)
    manager.append("one", "user", "Tôi tên là Mai Phương.")
    messages = ["Bối cảnh công nghệ cần rút gọn. " * 30 + str(i) for i in range(12)]
    for message in messages:
        manager.append("one", "user", message)
    ctx = manager.context("one")
    assert ctx["messages"] == [{"role": "user", "content": m} for m in messages[-2:]]
    assert manager.compaction_count("one") >= 2
    assert "Mai Phương" in ctx["summary"]
    assert len(ctx["summary"]) < sum(map(len, messages[:-2]))
    assert manager.compaction_count("other") == 0
    assert manager.context("other")["messages"] == []


def test_cross_session_recall(tmp_path: Path) -> None:
    config = make_config(tmp_path)
    base, advanced = BaselineAgent(config, True), AdvancedAgent(config, True)
    message = "Tôi tên là Mai Phương. Tôi sống ở Cần Thơ."
    for agent in (base, advanced):
        agent.reply("person", "learn", message)
    restarted = AdvancedAgent(config, True)
    answer = restarted.reply("person", "fresh", "Tên tôi và nơi tôi sống là gì?")["response"]
    assert "Mai Phương" in answer and "Cần Thơ" in answer
    assert "Mai Phương" not in base.reply("person", "fresh", "Tên tôi là gì?")["response"]
    assert "Mai Phương" not in restarted.reply("other", "other", "Tên tôi là gì?")["response"]
    assert base.memory_file_size("person") == 0


def test_compact_reduces_prompt_load_on_long_thread(tmp_path: Path) -> None:
    config = make_config(tmp_path)
    base, advanced = BaselineAgent(config, True), AdvancedAgent(config, True)
    for index in range(24):
        message = ("Hệ thống xử lý dữ liệu lớn cần theo dõi tải và độ trễ. " * 12) + str(index)
        for agent in (base, advanced):
            agent.reply("reader", "long", message)
    assert advanced.compaction_count("long") > 1
    assert 0 < advanced.prompt_token_usage("long") < base.prompt_token_usage("long") * 0.5
    assert advanced.token_usage("long") == base.token_usage("long")
