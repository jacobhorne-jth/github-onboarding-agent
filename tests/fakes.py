import hashlib
import json
import re

from agent.llm import ModelReply, ToolCall


class FakeEmbedder:
    """Deterministic bag-of-words embedder. Counts words as tokens."""

    def __init__(self):
        self.documents_embedded = 0

    def _embed(self, text):
        vector = [0.0] * 384
        for word in re.findall(r"[a-z]+", text.lower()):
            vector[int(hashlib.md5(word.encode()).hexdigest(), 16) % 384] += 1.0
        norm = sum(v * v for v in vector) ** 0.5 or 1.0
        return [v / norm for v in vector]

    def embed_documents(self, texts):
        self.documents_embedded += len(texts)
        return [self._embed(t) for t in texts]

    def embed_query(self, text):
        return self._embed(text)

    def count_tokens(self, texts):
        return [len(re.findall(r"\w+|[^\w\s]", t)) for t in texts]


def call(name, _id="c1", **args):
    return ToolCall(_id, name, json.dumps(args))


class ScriptedModel:
    """Replays replies in order, repeating the last one."""

    def __init__(self, *replies):
        self.replies = list(replies)
        self.requests = []

    def complete(self, messages, tools, tool_choice, timeout_s):
        self.requests.append((messages, tool_choice))
        reply = self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]
        if isinstance(reply, Exception):
            raise reply
        if isinstance(reply, str):
            return ModelReply(reply, input_tokens=10, output_tokens=2)
        calls = reply if isinstance(reply, list) else [reply]
        if tool_choice == "none":
            return ModelReply("No citation here at all, sorry.", input_tokens=10, output_tokens=2)
        return ModelReply("", calls, input_tokens=10, output_tokens=2)
