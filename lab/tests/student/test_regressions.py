"""Additional behavioral checks using names and facts outside supplied datasets."""
from dataclasses import replace
import unicodedata

import pytest

from agent_advanced import AdvancedAgent
from agent_baseline import BaselineAgent
from memory_store import (CompactMemoryManager, UserProfileStore, estimate_tokens,
                          extract_profile_updates, parse_facts)
from test_agents import make_config


@pytest.mark.parametrize("question", [
    "Mình nuôi con gì.",
    "Bạn thử nhớ lại xem đồ uống yêu thích của mình là gì.",
    "Mình đang ở Quy Nhơn phải không.",
    "Nhắc lại style trả lời mình thích và đồ uống yêu thích của mình.",
    "Nếu tôi sống ở Cần Thơ thì sao.",
    "Hình như tôi làm bác sĩ.",
])
def test_non_assertions_never_become_profile_facts(question):
    assert extract_profile_updates(question) == {}


def test_name_is_not_profession_and_compound_statement_is_extracted():
    facts = extract_profile_updates("Tên tôi là Diệu Linh. Tôi ở Quy Nhơn và đang làm kỹ sư dữ liệu.")
    assert facts == {"name": "Diệu Linh", "location": "Quy Nhơn", "profession": "kỹ sư dữ liệu"}


def test_correction_removes_old_values_and_recall_does_not_write(tmp_path):
    cfg = make_config(tmp_path)
    agent = AdvancedAgent(cfg, True)
    agent.reply("user", "learn", "Tôi sống ở Cần Thơ. Tôi làm giáo viên.")
    agent.reply("user", "learn", "Tôi không còn ở Cần Thơ, giờ tôi chuyển sang sống ở Quy Nhơn.")
    agent.reply("user", "learn", "Tôi không còn làm giáo viên nữa, giờ chuyển sang kỹ sư dữ liệu.")
    before = agent.profile_store.read_text("user")
    agent.reply("user", "ask", "Tôi sống ở Cần Thơ phải không.")
    assert agent.profile_store.read_text("user") == before
    answer = AdvancedAgent(cfg, True).reply("user", "fresh", "Tôi ở đâu và làm nghề gì?")["response"]
    assert "Quy Nhơn" in answer and "kỹ sư dữ liệu" in answer
    assert "Cần Thơ" not in answer and "giáo viên" not in answer
    assert "Cần Thơ" not in before and "giáo viên" not in before


def test_unicode_assertions_and_distinct_user_paths(tmp_path):
    facts = extract_profile_updates(unicodedata.normalize("NFD", "Tôi tên là Tú Anh. Tôi ở Quy Nhơn."))
    assert facts["name"] == "Tú Anh" and facts["location"] == "Quy Nhơn"
    store = UserProfileStore(tmp_path)
    ids = ["person", "Person", "../../outside", "a/b", "a_b", "C:\\outside", "用户"]
    paths = [store.path_for(user) for user in ids]
    assert len(set(paths)) == len(ids)
    assert all(path.resolve().is_relative_to(tmp_path.resolve()) for path in paths)
    for index, user in enumerate(ids):
        store.write_text(user, str(index))
    assert [store.read_text(user) for user in ids] == list(map(str, range(len(ids))))


@pytest.mark.parametrize("agent_class", [BaselineAgent, AdvancedAgent])
def test_reusing_thread_for_another_user_is_rejected(tmp_path, agent_class):
    agent = agent_class(make_config(tmp_path), True)
    agent.reply("first", "same", "Tôi tên là Tú Anh.")
    with pytest.raises(ValueError, match="another user"):
        agent.reply("second", "same", "Tên tôi là gì?")
    assert "Tú Anh" in agent.reply("first", "same", "Tên tôi là gì?")["response"]


def test_prompt_count_includes_profile_once_and_current_message_once(tmp_path):
    cfg = replace(make_config(tmp_path), compact_threshold_tokens=10000)
    agent = AdvancedAgent(cfg, True)
    profile = "# Ghi chú hồ sơ\nMột ghi chú thủ công không được mất.\n"
    agent.profile_store.write_text("person", profile)
    first = "Xin chào"
    response = agent.reply("person", "thread", first)
    assert response["prompt_tokens"] == estimate_tokens(profile) + estimate_tokens(first)
    message = "Tôi tên là Diệu Linh."
    second = agent.reply("person", "thread", message)
    current_profile = agent.profile_store.read_text("person")
    assert "Một ghi chú thủ công không được mất." in current_profile
    assert second["prompt_tokens"] == sum(map(estimate_tokens, (
        current_profile, first, response["response"], message)))


def test_summary_corrects_fact_and_context_cannot_mutate_internal_state():
    manager = CompactMemoryManager(40, 2)
    for text in ("Tôi ở Cần Thơ.", "Bối cảnh dài. " * 30,
                 "Tôi ở Quy Nhơn.", "Bối cảnh mới. " * 30, "gần một", "gần hai"):
        manager.append("thread", "user", text)
    ctx = manager.context("thread")
    assert parse_facts(ctx["summary"])["location"] == "Quy Nhơn"
    ctx["messages"][0]["content"] = "bị sửa từ bên ngoài"
    assert manager.context("thread")["messages"][0]["content"] == "gần một"


def test_single_oversized_message_does_not_increment_compaction():
    manager = CompactMemoryManager(10, 2)
    manager.append("thread", "user", "dài " * 200)
    assert manager.compaction_count("thread") == 0
    assert manager.context("thread")["messages"] == [{"role": "user", "content": "dài " * 200}]


@pytest.mark.parametrize("city", ["TP.HCM", "St.Louis"])
def test_dotted_location_survives_profile_restart(tmp_path, city):
    cfg = make_config(tmp_path)
    agent = AdvancedAgent(cfg, True)
    agent.reply("u", "learn", f"Tôi đang sống ở {city}. Tôi tên là Mỹ Duyên.")
    restarted = AdvancedAgent(cfg, True)
    assert restarted.profile_store.facts("u")["location"] == city
    assert restarted.profile_store.facts("u")["name"] == "Mỹ Duyên"
    assert city in restarted.reply("u", "fresh", "Tôi đang sống ở đâu?")["response"]


@pytest.mark.parametrize("message", [
    "Tôi đang sống ở Quy Nhơn, Hà Nội chỉ là nơi đi họp.",
    "Hà Nội chỉ là nơi đi họp, còn tôi đang sống ở Quy Nhơn.",
    "Tôi đang sống ở Quy Nhơn và Hà Nội chỉ là nơi đi họp.",
    "Tôi ở Hà Nội để đi họp, nhưng tôi đang sống ở Quy Nhơn.",
    "Tôi ở Hà Nội để đi họp và tôi đang sống ở Quy Nhơn.",
    "Tôi đang sống ở Quy Nhơn để tiện đi họp với nhóm.",
])
def test_meeting_noise_does_not_discard_independent_home(message):
    assert extract_profile_updates(message).get("location") == "Quy Nhơn"


@pytest.mark.parametrize("message", [
    "Tôi ở Hà Nội để đi họp.",
    "Tôi ở Hà Nội chỉ là nơi đi họp.",
])
def test_meeting_only_statement_cannot_replace_persisted_home(tmp_path, message):
    cfg = make_config(tmp_path)
    agent = AdvancedAgent(cfg, True)
    agent.reply("u", "learn", "Tôi sống ở Quy Nhơn.")
    agent.reply("u", "learn", message)
    answer = AdvancedAgent(cfg, True).reply("u", "fresh", "Tôi sống ở đâu?")["response"]
    assert "Quy Nhơn" in answer and "Hà Nội" not in answer


@pytest.mark.parametrize("correction", [
    "Tôi không còn là kỹ sư dữ liệu, giờ là bác sĩ.",
    "Tôi không còn làm kỹ sư dữ liệu nữa; bây giờ là bác sĩ.",
    "Tôi không còn là kỹ sư dữ liệu, hiện tại tôi làm bác sĩ.",
])
def test_elliptical_profession_correction_replaces_old_fact_after_restart(tmp_path, correction):
    cfg = make_config(tmp_path)
    agent = AdvancedAgent(cfg, True)
    agent.reply("u", "learn", "Tôi là kỹ sư dữ liệu.")
    agent.reply("u", "learn", correction)
    restarted = AdvancedAgent(cfg, True)
    assert restarted.profile_store.facts("u")["profession"] == "bác sĩ"
    answer = restarted.reply("u", "fresh", "Hiện tại tôi làm nghề gì?")["response"]
    assert "bác sĩ" in answer and "kỹ sư dữ liệu" not in answer


def test_unrelated_now_is_statement_does_not_change_profession(tmp_path):
    agent = AdvancedAgent(make_config(tmp_path), True)
    agent.reply("u", "learn", "Tôi làm kỹ sư dữ liệu.")
    agent.reply("u", "learn", "Giờ là mùa hè.")
    assert agent.profile_store.facts("u")["profession"] == "kỹ sư dữ liệu"
