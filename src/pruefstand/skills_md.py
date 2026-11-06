"""SKILL.md Parser und Token-Budgetierung (Phase 4, Task 13).

Liest SKILL.md-Dateien mit schmalem YAML-Frontmatter (name, description)
ausschließlich mit der Python-Standardbibliothek und beschränkt die Gesamtgröße
auf ein konfigurierbares Token-Budget.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import re


class SkillError(ValueError):
    """Raised when a SKILL.md file has invalid or missing frontmatter."""


@dataclass(frozen=True)
class Skill:
    name: str
    description: str
    body: str
    path: Path | None = None


_FRONTMATTER_PATTERN = re.compile(r"\A---\r?\n(.*?)\r?\n---\r?\n?(.*)\Z", re.DOTALL)


def parse_skill_text(content: str, path: Path | None = None) -> Skill:
    """Parse raw SKILL.md text into a Skill object."""
    match = _FRONTMATTER_PATTERN.match(content.strip())
    if not match:
        raise SkillError("SKILL.md must start with '---' and contain closing '---' frontmatter delimiter")

    fm_raw, body = match.group(1), match.group(2)
    meta: dict[str, str] = {}
    for line in fm_raw.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if ":" in line:
            key, val = line.split(":", 1)
            meta[key.strip().lower()] = val.strip().strip("\"'")

    name = meta.get("name")
    description = meta.get("description")

    if not name or not description:
        raise SkillError("SKILL.md frontmatter must contain non-empty 'name' and 'description'")

    return Skill(
        name=name,
        description=description,
        body=body.strip(),
        path=path,
    )


def load_skill_md(path: Path | str) -> Skill:
    """Read a SKILL.md file from disk."""
    p = Path(path)
    if not p.is_file():
        raise SkillError(f"Skill file not found: {p}")
    content = p.read_text(encoding="utf-8", errors="replace")
    return parse_skill_text(content, path=p)


def estimate_tokens(text: str) -> int:
    """Rough token estimation (approx 4 chars per token)."""
    return max(1, len(text) // 4)


def load_skills(
    paths: list[Path | str],
    max_skills_tokens: int = 4000,
) -> tuple[list[Skill], list[str]]:
    """Load multiple SKILL.md files within a token budget.

    Returns the loaded skills and any truncation/budget warning messages.
    """
    loaded: list[Skill] = []
    warnings: list[str] = []
    used_tokens = 0

    for path in paths:
        skill = load_skill_md(path)
        skill_text = f"{skill.name} {skill.description}\n{skill.body}"
        skill_tokens = estimate_tokens(skill_text)

        if used_tokens + skill_tokens > max_skills_tokens:
            allowed_tokens = max(0, max_skills_tokens - used_tokens)
            allowed_chars = allowed_tokens * 4
            truncated_body = skill.body[:allowed_chars] + "\n... [TRUNCATED DUE TO TOKEN BUDGET]"
            truncated_skill = Skill(
                name=skill.name,
                description=skill.description,
                body=truncated_body,
                path=skill.path,
            )
            loaded.append(truncated_skill)
            warnings.append(
                f"Skills token budget of {max_skills_tokens} exceeded. Truncated {skill.name}."
            )
            break
        else:
            loaded.append(skill)
            used_tokens += skill_tokens

    return loaded, warnings
