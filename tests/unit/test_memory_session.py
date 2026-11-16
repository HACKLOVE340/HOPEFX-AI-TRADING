"""Tests for ConversationSession memory and context management."""
import time

import pytest

import ollama_server
from ollama_server import ConversationSession


class TestConversationSession:
    def test_init(self):
        s = ConversationSession()
        assert s.max_turns > 0
        assert s.get_context() == ""

    def test_add_turn(self):
        s = ConversationSession()
        s.add_turn("What is a stop-loss?", "A stop-loss locks in your maximum loss.")
        context = s.get_context()
        assert "User" in context
        assert "Assistant" in context
        assert "stop-loss" in context.lower()

    def test_multi_turn_context(self):
        s = ConversationSession()
        s.add_turn("What is a stop-loss?", "A stop-loss locks in your maximum loss.")
        s.add_turn("What is leverage?", "Leverage magnifies gains and losses.")
        context = s.get_context()
        assert "stop-loss" in context.lower()
        assert "leverage" in context.lower()

    def test_history_bounded_by_max_turns(self):
        s = ConversationSession(max_turns=2)
        for i in range(10):
            s.add_turn(f"Question {i}", f"Answer {i}")
        history = s.get_history()
        assert len(history) <= 2 * 2  # max_turns * 2 messages

    def test_history_masks_sensitive(self):
        s = ConversationSession()
        s.add_turn(
            "My email is test@example.com and phone is 555-123-4567",
            "Got it, I have your email test@example.com"
        )
        history = s.get_history()
        # Sensitive data should be masked in stored history
        user_msg = history[0]["content"]
        assert "test@example.com" not in user_msg
        assert "555-123-4567" not in user_msg

    def test_semantic_index_built(self):
        s = ConversationSession()
        s.add_turn("What is a stop-loss?", "A stop-loss is the loss exit.")
        s.add_turn("What is leverage?", "Leverage magnifies gains and losses.")
        assert len(s._semantic_index) == 4  # 2 turns * 2 (user + assistant)

    def test_retrieve_relevant(self):
        s = ConversationSession()
        s.add_turn("What is a stop-loss?", "A stop-loss locks in maximum loss.")
        s.add_turn("What is leverage?", "Leverage magnifies gains and losses.")
        # Retrieve with a stop-loss query should find the stop-loss turn
        relevant = s.retrieve_relevant("What about stop-loss orders?")
        assert len(relevant) > 0
        assert any("stop" in r["content"].lower() for r in relevant)

    def test_clear(self):
        s = ConversationSession()
        s.add_turn("Hello", "Hi there")
        s.clear()
        assert s.get_context() == ""
        assert s.get_history() == []
        assert s._semantic_index == []

    def test_owner_isolation(self):
        s = ConversationSession()
        s.set_owner("user-123")
        assert s.is_owned_by("user-123")
        assert not s.is_owned_by("user-456")

    def test_age_seconds(self):
        s = ConversationSession()
        age = s.age_seconds()
        assert age >= 0
        assert age < 5  # Just created

    def test_last_access_updated(self):
        s = ConversationSession()
        time.sleep(0.01)
        s.add_turn("Hello", "Hi")
        assert s.last_access >= s.created_at

    def test_context_budget(self):
        s = ConversationSession(max_context_chars=500)
        s.add_turn("Tell me about trading", "Trading involves buying and selling assets.")
        context = s.get_context()
        assert len(context) <= 500 + 100  # Allow small margin

    def test_session_isolation(self):
        """Two sessions should not share history."""
        s1 = ollama_server.get_session("session-A")
        s2 = ollama_server.get_session("session-B")
        s1.add_turn("What is a stop-loss?", "A stop-loss locks in loss.")
        s2.add_turn("What is leverage?", "Leverage magnifies gains.")
        assert "stop-loss" in s1.get_context().lower()
        assert "leverage" in s2.get_context().lower()
        assert "leverage" not in s1.get_context().lower()

    def test_get_session_with_owner(self):
        s = ollama_server.get_session("test-session-owner", owner="user-42")
        assert s.is_owned_by("user-42")

    def test_get_session_same_id_same_instance(self):
        s1 = ollama_server.get_session("test-session-same")
        s2 = ollama_server.get_session("test-session-same")
        assert s1 is s2
