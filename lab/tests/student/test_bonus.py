"""B1/B2 controls and B3 wiring. Live transport here is a fake, not API evidence."""
from dataclasses import replace
from types import SimpleNamespace

import pytest

import agent_advanced
import agent_baseline
from agent_advanced import AdvancedAgent
from agent_baseline import BaselineAgent
from memory_store import estimate_tokens
from test_agents import make_config


def test_confidence_low_high_threshold_and_restart(tmp_path):
    cfg = make_config(tmp_path)
    strict = AdvancedAgent(cfg, True)
    assert strict.reply("user", "one", "Hình như tôi ở Quy Nhơn.")["accepted_facts"] == []
    assert strict.profile_store.facts("user") == {}
    assert strict.reply("user", "one", "Tôi ở Cần Thơ.")["accepted_facts"] == ["location"]
    strict.reply("user", "one", "Có lẽ tôi ở Quy Nhơn.")
    assert strict.profile_store.facts("user")["location"] == "Cần Thơ"
    relaxed = AdvancedAgent(replace(cfg, confidence_threshold=0.5), True)
    relaxed.reply("user", "new", "Có lẽ tôi ở Quy Nhơn.")
    assert AdvancedAgent(cfg, True).profile_store.facts("user")["location"] == "Quy Nhơn"


def test_confidence_zero_still_rejects_questions_jokes_and_hypotheses(tmp_path):
    agent = AdvancedAgent(replace(make_config(tmp_path), confidence_threshold=0), True)
    for message in ("Tôi ở Huế phải không?", "Nếu tôi ở Huế thì sao.", "Tôi ở Huế chỉ là câu đùa."):
        assert agent.reply("user", "one", message)["accepted_facts"] == []
    assert agent.memory_file_size("user") == 0


def test_decay_preview_apply_restart_and_no_resurrection(tmp_path):
    cfg = make_config(tmp_path)
    agent = AdvancedAgent(cfg, True)
    agent.reply("user", "old", "Tôi tên là Thảo Vy. Tôi ở Quy Nhơn. Tôi làm giáo viên.")
    before = agent.profile_store.read_text("user")
    ages = {"name": 365, "location": 90, "profession": 5}
    planned = agent.decay_memory("user", ages)
    assert planned == {"location": 0.125}
    assert agent.profile_store.read_text("user") == before
    assert agent.decay_memory("user", ages, dry_run=False) == planned
    for instance, thread in ((agent, "old"), (AdvancedAgent(cfg, True), "new")):
        response = instance.reply("user", thread, "Tên tôi, nơi tôi sống và nghề nghiệp là gì?")["response"]
        assert "Thảo Vy" in response and "giáo viên" in response
        assert "Quy Nhơn" not in response


def test_decay_recent_confirmation_keeps_fact_and_other_user(tmp_path):
    agent = AdvancedAgent(make_config(tmp_path), True)
    agent.reply("a", "a", "Tôi ở Quy Nhơn.")
    agent.reply("b", "b", "Tôi ở Cần Thơ.")
    assert agent.decay_memory("a", {"location": 1}, dry_run=False) == {}
    agent.decay_memory("a", {"location": 90}, dry_run=False)
    assert "Cần Thơ" in agent.reply("b", "b", "Tôi ở đâu?")["response"]


@pytest.mark.parametrize("kwargs", [
    {"elapsed_days": {"location": -1}},
    {"elapsed_days": {"location": float("nan")}},
    {"elapsed_days": {}, "half_life_days": 0},
    {"elapsed_days": {}, "minimum_score": 2},
])
def test_invalid_decay_is_rejected_without_writing(tmp_path, kwargs):
    agent = AdvancedAgent(make_config(tmp_path), True)
    with pytest.raises(ValueError):
        agent.decay_memory("user", **kwargs)
    assert agent.memory_file_size("user") == 0


@pytest.mark.parametrize("module,agent_class", [(agent_baseline, BaselineAgent), (agent_advanced, AdvancedAgent)])
def test_live_provider_wiring_and_force_offline(tmp_path, monkeypatch, module, agent_class):
    calls = []
    built = []

    class FakeModel:
        def invoke(self, messages):
            calls.append([dict(m) for m in messages])
            return SimpleNamespace(content="Fake transport response; not a live API result.",
                                   usage_metadata={"input_tokens": 17, "output_tokens": 9, "total_tokens": 26})

    def build(model_config):
        built.append(model_config)
        return FakeModel()

    monkeypatch.setattr(module, "build_chat_model", build)
    cfg = replace(make_config(tmp_path), live_mode=True)
    offline = agent_class(cfg, force_offline=True)
    assert offline.reply("u", "offline", "Xin chào")["mode"] == "offline"
    assert not calls and not built
    live = agent_class(cfg, force_offline=False)
    result = live.reply("u", "live", "Tôi tên là Thảo Vy.")
    assert result["mode"] == "live" and built == [cfg.model]
    assert result["provider_usage"] == {"input_tokens": 17, "output_tokens": 9, "total_tokens": 26}
    assert calls[0][-1] == {"role": "user", "content": "Tôi tên là Thảo Vy."}
    assert result["prompt_tokens"] == sum(estimate_tokens(m["content"]) for m in calls[0])
    if agent_class is AdvancedAgent:
        assert calls[0][0]["role"] == "system" and "Thảo Vy" in calls[0][0]["content"]


@pytest.mark.parametrize("threshold,accepted", [(0.95, True), (0.951, False)])
def test_confidence_threshold_boundary_persists_across_restart(tmp_path, threshold, accepted):
    cfg = replace(make_config(tmp_path), confidence_threshold=threshold)
    writer = AdvancedAgent(cfg, True)
    writer.reply("u", "train", "Tôi làm kỹ sư dữ liệu.")
    facts = AdvancedAgent(cfg, True).profile_store.facts("u")
    assert (facts.get("profession") == "kỹ sư dữ liệu") is accepted


def test_decay_boundary_manual_notes_and_reconfirmation(tmp_path):
    agent = AdvancedAgent(make_config(tmp_path), True)
    agent.profile_store.write_text("u", "Ghi chú thủ công phải được giữ.\n")
    agent.reply("u", "train", "Tôi ở Quy Nhơn.")
    # Removal is strictly below the threshold, and a just-confirmed fact has age zero.
    assert agent.decay_memory("u", {"location": 90}, minimum_score=0.125, dry_run=False) == {}
    assert agent.decay_memory("u", {"location": 0}, dry_run=False) == {}
    assert agent.profile_store.facts("u")["location"] == "Quy Nhơn"
    agent.decay_memory("u", {"location": 90}, dry_run=False)
    assert agent.profile_store.facts("u") == {}
    assert "Ghi chú thủ công phải được giữ." in agent.profile_store.read_text("u")


def test_live_comparison_requires_explicit_live_configuration(tmp_path):
    from benchmark import run_live_comparison
    with pytest.raises(ValueError, match="explicitly configured"):
        run_live_comparison(make_config(tmp_path), tmp_path / "trace.json")
    assert not (tmp_path / "trace.json").exists()


@pytest.mark.parametrize("agent_class", [BaselineAgent, AdvancedAgent])
def test_empty_live_response_is_not_replaced_with_offline_answer(tmp_path, agent_class):
    class EmptyModel:
        def invoke(self, messages):
            return None

    agent = agent_class(make_config(tmp_path), True)
    agent.langchain_agent = EmptyModel()
    with pytest.raises(ValueError, match="empty response"):
        agent.reply("u", "one", "Tên tôi là gì?")
    assert agent.token_usage("one") == 0
