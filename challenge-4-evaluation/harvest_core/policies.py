"""Loads the policy file and renders it into prompt text."""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import yaml

POLICY_FILE = Path(__file__).with_name("policies.yaml")


@dataclass(frozen=True)
class Policy:
    id: str
    title: str
    text: str


@dataclass(frozen=True)
class PolicyBook:
    company: dict
    policies: tuple[Policy, ...]
    faqs: tuple[tuple[str, str], ...]

    @property
    def ids(self) -> list[str]:
        return [p.id for p in self.policies]

    def get(self, policy_id: str) -> Policy:
        for p in self.policies:
            if p.id == policy_id:
                return p
        raise KeyError(policy_id)

    def render(self) -> str:
        """Plain-text policy reference that both prompt versions embed."""
        c = self.company
        lines = [
            f"Company: {c['name']}. {c['summary']}",
            f"Support hours: {c['support_hours']}",
            f"Support email: {c['support_email']}",
            "",
            "POLICIES",
        ]
        for p in self.policies:
            lines.append(f"{p.id} {p.title}: {p.text}")
        lines += ["", "FAQS"]
        for q, a in self.faqs:
            lines.append(f"Q: {q}")
            lines.append(f"A: {a}")
        return "\n".join(lines)


def parse_policy_book(data: dict) -> PolicyBook:
    if not isinstance(data, dict):
        raise ValueError("Policy file must be a mapping")
    for key in ("company", "policies", "faqs"):
        if key not in data:
            raise ValueError(f"Policy file is missing '{key}'")
    policies = []
    seen = set()
    for raw in data["policies"]:
        for field in ("id", "title", "text"):
            if not str(raw.get(field, "")).strip():
                raise ValueError(f"Policy entry {raw!r} is missing '{field}'")
        pid = raw["id"].strip()
        if pid in seen:
            raise ValueError(f"Duplicate policy id {pid}")
        seen.add(pid)
        policies.append(
            Policy(id=pid, title=raw["title"].strip(), text=" ".join(raw["text"].split()))
        )
    faqs = tuple((f["q"].strip(), f["a"].strip()) for f in data["faqs"])
    return PolicyBook(company=data["company"], policies=tuple(policies), faqs=faqs)


@lru_cache(maxsize=1)
def load_policy_book(path: str | None = None) -> PolicyBook:
    file = Path(path) if path else POLICY_FILE
    with open(file, encoding="utf-8") as fh:
        return parse_policy_book(yaml.safe_load(fh))
