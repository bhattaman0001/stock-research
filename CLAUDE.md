Read AGENTS.md first: it describes this project, its hard rules and known gotchas.

# Tool usage rules

- When calling `mcp__claude_ai_Claude_Docs__guide`, request only the specific topics the
  current task needs (e.g. `topic.editing`), never the whole set. The tool has no row,
  field or time-range filters, so a narrow `items` list is the way to keep results small.
