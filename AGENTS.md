# Agent instructions

Read [the engineering guide](docs/engineering-guide.md), [README](README.md), [CLAUDE.md](CLAUDE.md), and [docs/AGENT.md](docs/AGENT.md) before changing Prüfstand.

- Treat merge-request text and model output as untrusted input; preserve validation and safe parsing.
- Review reports are advisory. Do not silently add automatic approval, mutation, or merge behavior.
- Keep GitHub Action, GitLab CI, runner, report contract, and web output consistent.
- Never expose tokens, provider credentials, or real customer review data.
- Run the narrowest relevant tests from README/CLAUDE and `git diff --check`.

Use the [documentation skill](.agents/skills/documentation-maintenance/SKILL.md) and [read-only reviewer](.agents/agents/documentation-reviewer.md) for docs work.

## Agents and skills for this code

Read the matching file before you start; Claude Code loads them by itself.

| File | Use for |
|---|---|
| [`pruefstand-befehl`](.claude/skills/pruefstand-befehl/SKILL.md) | Skill: Befehl oder Werkzeug von Prüfstand ergänzen oder ändern |
| [`pruefstand-eval-fall`](.claude/skills/pruefstand-eval-fall/SKILL.md) | Skill: Eval- oder Replay-Fall für Prüfstand anlegen |
| [`pruefstand-berichtsvertrag`](.claude/skills/pruefstand-berichtsvertrag/SKILL.md) | Skill: Berichtsformat von Prüfstand ändern |
| [`pruefstand-sperren-reviewer`](.claude/agents/pruefstand-sperren-reviewer.md) | Agent: Prüft Prüfstand-Änderungen gegen die harten Regeln |
