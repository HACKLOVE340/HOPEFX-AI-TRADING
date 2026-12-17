"""Tests for semantic retrieval and intent classification."""

import pytest

from ai.assistant.semantic import (
    INTENT_CATEGORIES,
    RetrievalResult,
    SemanticRetriever,
    SemanticScore,
    TFIDFVectorizer,
    classify_intent,
    detect_unsupported_question,
    tokenize,
)


SAMPLE_TOPICS = {
    "stop_loss": [
        "The stop-loss is the loss exit that locks in your maximum loss on a trade.",
        "A stop-loss order automatically closes your position when price reaches the set level.",
    ],
    "take_profit": [
        "The take-profit is the profit exit that closes a trade when it reaches the target.",
    ],
    "leverage": [
        "Leverage magnifies both gains and losses in trading positions.",
        "High leverage can cause losses that exceed your initial deposit.",
    ],
    "risk_management": [
        "Risk management controls position sizing and exposure limits.",
    ],
    "rsi": [
        "The RSI or Relative Strength Index is a momentum oscillator measuring price speed.",
        "RSI above 70 suggests overbought conditions in the market.",
    ],
    "account": [
        "Your account balance shows available funds and equity in the platform.",
    ],
    "order": [
        "An order is a request to buy or sell a symbol in the market.",
    ],
    "paper_trading": [
        "Paper trading simulates trades without real money on the platform.",
    ],
}


class TestTokenize:
    def test_tokenize_basic(self):
        tokens = tokenize("The quick brown fox")
        assert "the" in tokens
        assert "quick" in tokens
        assert "brown" in tokens
        assert "fox" in tokens

    def test_tokenize_lowercase(self):
        tokens = tokenize("STOP-LOSS Take-Profit")
        assert "stop" in tokens
        assert "loss" in tokens
        assert "take" in tokens
        assert "profit" in tokens

    def test_tokenize_strips_short(self):
        tokens = tokenize("a bc def ghij")
        assert "a" not in tokens  # 1 char stripped
        assert "bc" in tokens  # 2 chars kept


class TestTFIDFVectorizer:
    def test_fit_and_transform(self):
        vec = TFIDFVectorizer()
        vec.fit(["the cat sat", "the dog ran"])
        v = vec.transform("the cat")
        assert isinstance(v, dict)
        assert len(v) > 0

    def test_fit_sets_vocab(self):
        vec = TFIDFVectorizer()
        vec.fit(["stop loss trade", "leverage position trade"])
        assert "stop" in vec.vocab
        assert "leverage" in vec.vocab

    def test_transform_returns_dict(self):
        vec = TFIDFVectorizer()
        vec.fit(["stop loss trade"])
        v = vec.transform("stop loss")
        assert isinstance(v, dict)

    def test_cosine_similarity_identical(self):
        vec = TFIDFVectorizer()
        vec.fit(["the cat sat", "the cat sat"])
        v0 = vec.transform("the cat sat")
        v1 = vec.transform("the cat sat")
        sim = vec.cosine_similarity(v0, v1)
        assert sim == pytest.approx(1.0, abs=0.01)

    def test_cosine_similarity_different(self):
        vec = TFIDFVectorizer()
        vec.fit(["the cat sat", "the dog ran"])
        v0 = vec.transform("the cat sat")
        v1 = vec.transform("the dog ran")
        sim = vec.cosine_similarity(v0, v1)
        assert 0 < sim < 0.5

    def test_cosine_similarity_empty(self):
        vec = TFIDFVectorizer()
        assert vec.cosine_similarity({}, {}) == 0.0
        assert vec.cosine_similarity({}, {"a": 1.0}) == 0.0


class TestSemanticRetriever:
    def test_init(self):
        retriever = SemanticRetriever(SAMPLE_TOPICS)
        assert retriever.sentence_topics == SAMPLE_TOPICS

    def test_score_sentences(self):
        retriever = SemanticRetriever(SAMPLE_TOPICS)
        scores = retriever.score_sentences("What is a stop-loss?", "stop_loss")
        assert len(scores) > 0
        assert all(isinstance(s, SemanticScore) for s in scores)

    def test_score_sentences_finds_stop_loss(self):
        retriever = SemanticRetriever(SAMPLE_TOPICS)
        scores = retriever.score_sentences("What is a stop-loss?", "stop_loss")
        best = scores[0]
        assert "stop" in best.sentence.lower()

    def test_score_sentences_sorted_desc(self):
        retriever = SemanticRetriever(SAMPLE_TOPICS)
        scores = retriever.score_sentences("leverage loss", "leverage")
        assert scores == sorted(scores, key=lambda s: s.combined_score, reverse=True)

    def test_retrieve(self):
        retriever = SemanticRetriever(SAMPLE_TOPICS)
        result = retriever.retrieve("How does leverage work?")
        assert isinstance(result, RetrievalResult)
        assert result.best_topic == "leverage"
        assert result.confidence > 0.1

    def test_retrieve_finds_rsi(self):
        retriever = SemanticRetriever(SAMPLE_TOPICS)
        result = retriever.retrieve("What is the Relative Strength Index?")
        assert result.best_topic == "rsi"

    def test_retrieve_finds_account(self):
        retriever = SemanticRetriever(SAMPLE_TOPICS)
        result = retriever.retrieve("Where can I see my account balance?")
        assert result.best_topic == "account"

    def test_retrieve_finds_stop_loss(self):
        retriever = SemanticRetriever(SAMPLE_TOPICS)
        result = retriever.retrieve("What is a stop-loss order?")
        assert result.best_topic == "stop_loss"

    def test_retrieve_finds_order(self):
        retriever = SemanticRetriever(SAMPLE_TOPICS)
        result = retriever.retrieve("How do I place an order to buy?")
        assert result.best_topic == "order"

    def test_detect_ambiguity_returns_tuple(self):
        retriever = SemanticRetriever(SAMPLE_TOPICS)
        ambiguous, second = retriever.detect_ambiguity("What is a stop-loss?")
        assert isinstance(ambiguous, bool)
        assert second is None or isinstance(second, str)


class TestIntentClassification:
    def test_intent_categories_exist(self):
        assert "general_knowledge" in INTENT_CATEGORIES
        assert "financial_education" in INTENT_CATEGORIES
        assert "trading_analysis" in INTENT_CATEGORIES
        assert "platform_documentation" in INTENT_CATEGORIES
        assert "operational_account" in INTENT_CATEGORIES
        assert "market_information" in INTENT_CATEGORIES
        assert "technical_support" in INTENT_CATEGORIES
        assert "administrative" in INTENT_CATEGORIES
        assert "authorized_action" in INTENT_CATEGORIES

    def test_classify_stop_loss(self):
        intent, conf = classify_intent("What is a stop-loss in trading?")
        assert intent in ("general_knowledge", "financial_education")
        assert conf > 0.0

    def test_classify_account(self):
        intent, conf = classify_intent("What is my account balance?")
        assert intent == "operational_account"
        assert conf > 0.0

    def test_classify_order(self):
        intent, conf = classify_intent("How do I place an order?")
        assert intent in ("platform_documentation", "authorized_action")
        assert conf > 0.0

    def test_classify_support(self):
        intent, conf = classify_intent("I am getting an error, help me fix it")
        assert intent == "technical_support"
        assert conf > 0.0

    def test_classify_admin(self):
        intent, conf = classify_intent("How do I manage user permissions as admin?")
        assert intent == "administrative"
        assert conf > 0.0

    def test_classify_market(self):
        intent, conf = classify_intent("What is the current gold price?")
        assert intent == "market_information"
        assert conf > 0.0


class TestUnsupportedQuestionDetection:
    def test_weather_is_unsupported(self):
        retriever = SemanticRetriever(SAMPLE_TOPICS)
        assert detect_unsupported_question("What is the weather like on Mars?", retriever) is True

    def test_recipe_is_unsupported(self):
        retriever = SemanticRetriever(SAMPLE_TOPICS)
        assert detect_unsupported_question("How do I bake a cake?", retriever) is True

    def test_joke_is_unsupported(self):
        retriever = SemanticRetriever(SAMPLE_TOPICS)
        assert detect_unsupported_question("Tell me a funny joke", retriever) is True

    def test_sports_is_unsupported(self):
        retriever = SemanticRetriever(SAMPLE_TOPICS)
        assert detect_unsupported_question("Who won the football match?", retriever) is True

    def test_stop_loss_is_supported(self):
        retriever = SemanticRetriever(SAMPLE_TOPICS)
        assert detect_unsupported_question("What is a stop-loss?", retriever) is False

    def test_leverage_is_supported(self):
        retriever = SemanticRetriever(SAMPLE_TOPICS)
        assert detect_unsupported_question("How does leverage work in trading?", retriever) is False

    def test_rsi_is_supported(self):
        retriever = SemanticRetriever(SAMPLE_TOPICS)
        assert detect_unsupported_question("What is the RSI indicator?", retriever) is False

    def test_market_forecast_not_false_positive(self):
        """Market forecast should not be flagged as weather forecast."""
        retriever = SemanticRetriever(SAMPLE_TOPICS)
        assert detect_unsupported_question("What is the market forecast for gold?", retriever) is False

    def test_account_question_supported(self):
        retriever = SemanticRetriever(SAMPLE_TOPICS)
        assert detect_unsupported_question("Where can I see my account balance?", retriever) is False

    def test_empty_query(self):
        retriever = SemanticRetriever(SAMPLE_TOPICS)
        result = detect_unsupported_question("", retriever)
        assert isinstance(result, bool)
