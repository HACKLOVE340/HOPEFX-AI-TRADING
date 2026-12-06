"""
HOPEFX AI Assistant — Semantic Retrieval Engine

Upgrades the assistant's understanding from keyword matching to semantic
relevance scoring using TF-IDF term vectors. This complements the
existing keyword-based topic detection in ollama_server.py by scoring
sentences based on the overall meaning of the user's query rather than
just counting matching words.

Integrates with the existing knowledge infrastructure:
  - ai/assistant/knowledge.py — platform facts and documentation
  - ai/assistant/retrieval.py — BM25 retrieval over curated corpora
  - ai/assistant/rerank.py — existing reranking logic

The engine:
  1. Builds TF-IDF vectors from the corpus sentences
  2. Computes TF-IDF vectors for user queries
  3. Scores sentences by cosine similarity
  4. Combines semantic scores with keyword scores for final ranking
  5. Detects confidence levels and ambiguity
"""

from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass, field

_AMBIGUOUS_MIN_CONFIDENCE = 0.2
_GENERAL_KNOWLEDGE_CONFIDENCE_FLOOR = 0.25
_LOW_CONFIDENCE_FLOOR = 0.10
_LOW_INTENT_CONFIDENCE = 0.3
_MIN_BEST_TOPIC_SCORE = 0.05
_MIN_TOPICS_FOR_RUNNER_UP = 2
_NO_TOPIC_CONFIDENCE_FLOOR = 0.15
_WEAK_INTENT_CONFIDENCE = 0.4
_WEAK_MATCH_CONFIDENCE_FLOOR = 0.15


# ── TF-IDF vectorizer ───────────────────────────────────────────────────────


def tokenize(text: str) -> list[str]:
    """Tokenize text into lowercase word tokens (2+ chars)."""
    return re.findall(r"[a-z]{2,}", text.lower())


class TFIDFVectorizer:
    """Simple TF-IDF vectorizer for sentence-level retrieval."""

    def __init__(self, max_features: int = 500):
        self.max_features = max_features
        self.idf: dict[str, float] = {}
        self.vocab: set[str] = set()
        self._doc_freq: Counter[str] = Counter()
        self._n_docs = 0

    def fit(self, documents: list[str]) -> TFIDFVectorizer:
        """Fit the vectorizer on a corpus of documents."""
        self._doc_freq = Counter()
        self._n_docs = len(documents)
        all_tokens = Counter()

        for doc in documents:
            tokens = set(tokenize(doc))
            for token in tokens:
                self._doc_freq[token] += 1
                all_tokens[token] += 1

        # Select top features by document frequency
        self.vocab = set(t for t, _ in all_tokens.most_common(self.max_features))

        # Compute IDF
        n = max(self._n_docs, 1)
        for token in self.vocab:
            # Smoothed IDF
            self.idf[token] = math.log((n + 1) / (self._doc_freq[token] + 1)) + 1.0

        return self

    def transform(self, text: str) -> dict[str, float]:
        """Transform a single text into a TF-IDF vector."""
        tokens = tokenize(text)
        term_freq = Counter(t for t in tokens if t in self.vocab)
        if not term_freq:
            return {}

        vector = {}
        for term, tf in term_freq.items():
            vector[term] = tf * self.idf[term]

        # L2 normalize
        norm = math.sqrt(sum(v * v for v in vector.values()))
        if norm > 0:
            for term in vector:
                vector[term] /= norm

        return vector

    def cosine_similarity(self, vec1: dict[str, float], vec2: dict[str, float]) -> float:
        """Compute cosine similarity between two TF-IDF vectors."""
        if not vec1 or not vec2:
            return 0.0
        # Vectors are pre-normalized, so dot product = cosine
        common = set(vec1.keys()) & set(vec2.keys())
        return sum(vec1[t] * vec2[t] for t in common)


# ── Semantic scorer ─────────────────────────────────────────────────────────


@dataclass
class SemanticScore:
    """Score for a single sentence against a query."""

    sentence: str
    semantic_score: float  # TF-IDF cosine similarity
    keyword_score: float  # keyword overlap score
    combined_score: float  # weighted combination
    confidence: float = 0.0  # 0-1, how confident the match is


@dataclass
class RetrievalResult:
    """Result of semantic retrieval for a query."""

    topic: str
    scores: list[SemanticScore] = field(default_factory=list)
    confidence: float = 0.0
    ambiguous: bool = False
    best_topic: str | None = None


class SemanticRetriever:
    """Semantic retrieval engine for the AI assistant."""

    def __init__(
        self,
        sentence_topics: dict[str, list[str]],
        semantic_weight: float = 0.6,
        keyword_weight: float = 0.4,
        confidence_threshold: float = 0.15,
        ambiguity_threshold: float = 0.10,
    ):
        """
        Args:
            sentence_topics: Map of topic -> list of sentences (from ollama_server)
            semantic_weight: Weight for TF-IDF semantic score (0-1)
            keyword_weight: Weight for keyword overlap score (0-1)
            confidence_threshold: Minimum combined score for a match
            ambiguity_threshold: If top two topics are close, flag ambiguous
        """
        self.sentence_topics = sentence_topics
        self.semantic_weight = semantic_weight
        self.keyword_weight = keyword_weight
        self.confidence_threshold = confidence_threshold
        self.ambiguity_threshold = ambiguity_threshold

        # Build TF-IDF vectorizer from all sentences
        all_sentences = []
        for sentences in sentence_topics.values():
            all_sentences.extend(sentences)

        self.vectorizer = TFIDFVectorizer()
        self.vectorizer.fit(all_sentences)

        # Pre-compute sentence vectors
        self._sentence_vectors: dict[str, dict[str, float]] = {}
        for sentences in sentence_topics.values():
            for s in sentences:
                self._sentence_vectors[s] = self.vectorizer.transform(s)

    def score_sentences(self, query: str, topic: str, max_results: int = 5) -> list[SemanticScore]:
        """Score all sentences in a topic against the query."""
        query_vec = self.vectorizer.transform(query)
        query_tokens = set(tokenize(query))

        scores = []
        for sentence in self.sentence_topics.get(topic, []):
            # Semantic score
            sent_vec = self._sentence_vectors.get(sentence, {})
            semantic = self.vectorizer.cosine_similarity(query_vec, sent_vec)

            # Keyword score (term overlap)
            sent_tokens = set(tokenize(sentence))
            overlap = query_tokens & sent_tokens
            keyword = len(overlap) / max(len(query_tokens), 1) if query_tokens else 0

            # Combined score
            combined = self.semantic_weight * semantic + self.keyword_weight * keyword

            # Confidence: based on combined score and overlap ratio
            confidence = min(1.0, combined * 2.0 + keyword * 0.5) if combined > 0 else 0.0

            scores.append(
                SemanticScore(
                    sentence=sentence,
                    semantic_score=semantic,
                    keyword_score=keyword,
                    combined_score=combined,
                    confidence=confidence,
                )
            )

        # Sort by combined score descending
        scores.sort(key=lambda x: x.combined_score, reverse=True)
        return scores[:max_results]

    def retrieve(self, query: str, max_topics: int = 3) -> RetrievalResult:
        """Retrieve the best matching sentences across all topics."""
        query_tokens = set(tokenize(query))

        # Score all topics
        topic_scores: dict[str, float] = {}
        all_scores: dict[str, list[SemanticScore]] = {}

        for topic, sentences in self.sentence_topics.items():
            if not sentences:
                continue
            scores = self.score_sentences(query, topic, max_results=3)
            if not scores:
                continue

            # Topic score = average of top 3 sentence scores
            top_scores = [s.combined_score for s in scores[:3]]
            topic_score = sum(top_scores) / len(top_scores)

            # Boost by keyword coverage of the topic
            topic_text = " ".join(sentences[:10])
            topic_tokens = set(tokenize(topic_text))
            coverage = len(query_tokens & topic_tokens) / max(len(query_tokens), 1)
            topic_score = topic_score * 0.7 + coverage * 0.3

            topic_scores[topic] = topic_score
            all_scores[topic] = scores

        # Sort topics by score
        sorted_topics = sorted(topic_scores.items(), key=lambda x: x[1], reverse=True)

        if not sorted_topics:
            return RetrievalResult(topic="", confidence=0.0, ambiguous=False)

        best_topic, best_score = sorted_topics[0]

        # Ambiguity detection: if top two topics are very close
        ambiguous = False
        if len(sorted_topics) >= _MIN_TOPICS_FOR_RUNNER_UP:
            second_score = sorted_topics[1][1]
            if best_score > 0 and (best_score - second_score) / best_score < self.ambiguity_threshold:
                ambiguous = True

        # Confidence: normalize the best score
        confidence = min(1.0, best_score * 1.5)

        # If confidence is too low, mark as no good match
        if best_score < self.confidence_threshold:
            return RetrievalResult(
                topic="",
                confidence=confidence,
                ambiguous=ambiguous,
                best_topic=best_topic if best_score > _MIN_BEST_TOPIC_SCORE else None,
            )

        # Get the best sentences from the best topic
        best_sentences = all_scores.get(best_topic, [])

        return RetrievalResult(
            topic=best_topic,
            scores=best_sentences,
            confidence=confidence,
            ambiguous=ambiguous,
            best_topic=best_topic,
        )

    def detect_ambiguity(self, query: str) -> tuple[bool, str | None]:
        """Detect if a query is ambiguous and suggest clarification."""
        result = self.retrieve(query)
        if result.ambiguous and result.confidence > _AMBIGUOUS_MIN_CONFIDENCE:
            # Find the second-best topic
            sorted_topics = sorted(
                ((t, self.score_sentences(query, t, 1)) for t in self.sentence_topics),
                key=lambda x: x[1][0].combined_score if x[1] else 0,
                reverse=True,
            )
            if len(sorted_topics) >= _MIN_TOPICS_FOR_RUNNER_UP and sorted_topics[0][1] and sorted_topics[1][1]:
                second_topic = sorted_topics[1][0]
                return True, second_topic
        return False, None


# ── Intent classification ──────────────────────────────────────────────────

# Intent categories beyond simple keyword matching
INTENT_CATEGORIES = {
    "general_knowledge": [
        "what is",
        "what are",
        "explain",
        "define",
        "meaning of",
        "tell me about",
        "describe",
        "how does",
        "what does",
    ],
    "financial_education": [
        "trading",
        "invest",
        "portfolio",
        "stock",
        "bond",
        "dividend",
        "interest rate",
        "inflation",
        "economy",
    ],
    "trading_analysis": [
        "signal",
        "trend",
        "pattern",
        "analysis",
        "forecast",
        "prediction",
        "strategy",
        "entry",
        "exit",
        "indicator",
    ],
    "platform_documentation": [
        "how do i",
        "how to",
        "where is",
        "setup",
        "configure",
        "feature",
        "dashboard",
        "page",
        "button",
    ],
    "operational_account": [
        "my account",
        "balance",
        "position",
        "portfolio value",
        "wallet",
        "equity",
        "pnl",
        "profit and loss",
    ],
    "market_information": [
        "price",
        "rate",
        "market",
        "stock price",
        "gold price",
        "bitcoin",
        "crypto",
        "forex",
        "current",
        "latest",
    ],
    "technical_support": ["error", "bug", "not working", "broken", "issue", "problem", "help", "support", "fix"],
    "administrative": ["admin", "permission", "role", "access", "manage", "configure", "settings", "policy"],
    "authorized_action": [
        "place order",
        "execute",
        "buy",
        "sell",
        "open position",
        "close position",
        "trade",
        "submit",
    ],
}


def classify_intent(query: str) -> tuple[str, float]:
    """Classify the intent of a query with confidence.

    Returns (intent_category, confidence).
    """
    query_lower = query.lower()
    query_tokens = set(tokenize(query))

    best_intent = "general_knowledge"
    best_score = 0.0

    for intent, keywords in INTENT_CATEGORIES.items():
        score = 0.0
        for kw in keywords:
            if kw in query_lower:
                score += 1.0
        # Also check token overlap
        for kw in keywords:
            kw_tokens = set(tokenize(kw))
            overlap = query_tokens & kw_tokens
            if overlap:
                score += len(overlap) * 0.3

        if score > best_score:
            best_score = score
            best_intent = intent

    # Normalize confidence
    confidence = min(1.0, best_score / 3.0) if best_score > 0 else 0.2

    return best_intent, confidence


# Keywords that indicate a question is outside the HOPEFX trading domain
_OUT_OF_DOMAIN_KEYWORDS = {
    "weather",
    "temperature",
    "forecast",
    "rain",
    "snow",
    "sunny",
    "climate",
    "recipe",
    "bake",
    "cook",
    "ingredient",
    "oven",
    "cake",
    "bread",
    "meal",
    "capital",
    "country",
    "geography",
    "city",
    "continent",
    "population",
    "joke",
    "funny",
    "humor",
    "song",
    "music",
    "movie",
    "actor",
    "celebrity",
    "sports",
    "football",
    "soccer",
    "basketball",
    "baseball",
    "tennis",
    "medical",
    "doctor",
    "medicine",
    "illness",
    "health",
    "symptom",
    "diagnose",
    "history",
    "war",
    "battle",
    "empire",
    "king",
    "queen",
    "president",
    "programming",
    "code",
    "python",
    "javascript",
    "compile",
    "algorithm",
    "mathematics",
    "equation",
    "theorem",
    "geometry",
    "algebra",
    "politics",
    "election",
    "vote",
    "government",
    "policy",
    "language",
    "translation",
    "grammar",
    "vocabulary",
    "fashion",
    "clothing",
    "style",
    "design",
    "game",
    "gameplay",
    "level",
    "player",
}


def detect_unsupported_question(query: str, retriever: SemanticRetriever) -> bool:
    """Detect if a question is outside the assistant's knowledge base.

    Returns True if the question should trigger an abstention response.
    Uses domain-exclusion heuristics plus retrieval/intent confidence.
    """
    query_lower = query.lower()
    tokenize(query)

    # Strong signal: explicit out-of-domain keywords
    for kw in _OUT_OF_DOMAIN_KEYWORDS:
        if kw in query_lower:
            # Allow if it's clearly a trading context (e.g., "market forecast")
            trading_context = any(
                term in query_lower for term in ("trade", "trading", "market", "price", "signal", "position", "order")
            )
            if not trading_context:
                return True

    result = retriever.retrieve(query)
    intent, intent_conf = classify_intent(query)

    # If retrieval confidence is very low and the query doesn't match
    # any known intent, it's likely unsupported
    if result.confidence < _LOW_CONFIDENCE_FLOOR and intent_conf < _LOW_INTENT_CONFIDENCE:
        return True

    # If the best topic score is negligible
    if result.best_topic is None and result.confidence < _NO_TOPIC_CONFIDENCE_FLOOR:
        return True

    # If the best retrieval is weak (below threshold) and the intent is
    # general knowledge with no financial/platform overlap, abstain
    if result.confidence < _GENERAL_KNOWLEDGE_CONFIDENCE_FLOOR and intent == "general_knowledge":
        return True

    # If there's no meaningful overlap with any known topic
    return result.confidence < _WEAK_MATCH_CONFIDENCE_FLOOR and intent_conf < _WEAK_INTENT_CONFIDENCE
