"""Shared parsing of the Wiki Markdown conventions. No repository I/O."""

from __future__ import annotations

import re

FRONTMATTER = re.compile(r"^---[ \t]*\n(.*?)\n---[ \t]*(?:\n|$)", re.S)
ALLOWED_RELATION_KEYS = {"depends_on", "refines", "conflicts_with", "supersedes", "related"}
RELATION_VALUE_PATTERN = re.compile(r"^(\[\]|\[\[[^\]]+\]\](?:\s*,\s*\[\[[^\]]+\]\])*)$")


def strip_code(text: str, *, strip_inline: bool = True, keep_lines: bool = False) -> str:
    lines = []
    fence = ""
    list_indent: int | None = None
    for line in text.splitlines(keepends=True):
        keep = False
        if fence:
            if re.fullmatch(r" {0,3}" + re.escape(fence[0]) + "{" + str(len(fence)) + r",}[ \t]*\n?", line):
                fence = ""
        elif opening := re.match(r"^ {0,3}(`{3,}|~{3,})", line):
            fence = opening[1]
        elif line.startswith(("    ", "\t")):
            indent = len(line) - len(line.lstrip(" \t"))
            if list_indent is not None and re.match(r"(?:[-+*]|\d+[.)])\s+", line.lstrip()):
                keep = True
                list_indent = indent
        else:
            keep = True
            item = re.match(r"^( {0,3})(?:[-+*]|\d+[.)])\s+", line)
            if item:
                list_indent = len(item[1])
            elif line.strip():
                list_indent = None
        if keep:
            lines.append(line)
        elif keep_lines:
            lines.append("\n")
    text = "".join(lines)
    return re.sub(r"(`+).*?\1", "", text, flags=re.S) if strip_inline else text


def extract_frontmatter(text: str) -> str | None:
    match = FRONTMATTER.match(text)
    return match.group(1) if match else None


def parse_inline_list(value: str) -> list[str]:
    value = value.strip()
    if not value:
        return []
    if value.startswith("[") and value.endswith("]"):
        return [item.strip().strip("'\"") for item in value.strip("[]").split(",") if item.strip()]
    return [value.strip().strip("'\"")]


def unquote_yaml_scalar(value: str) -> str:
    value = value.strip()
    if len(value) >= 2 and value[0] == "'":
        i = 1
        while i < len(value):
            if value[i] == "'":
                if i + 1 < len(value) and value[i + 1] == "'":
                    i += 2
                    continue
                if i == len(value) - 1:
                    return value[1:-1].replace("''", "'")
                break
            i += 1
    elif len(value) >= 2 and value[0] == '"':
        i = 1
        while i < len(value):
            if value[i] == "\\" and i + 1 < len(value):
                i += 2
                continue
            if value[i] == '"':
                if i == len(value) - 1:
                    escapes = {"b": "\b", "f": "\f", "n": "\n", "r": "\r", "t": "\t"}
                    return re.sub(r'\\(["\\/bfnrt])', lambda m: escapes.get(m.group(1), m.group(1)), value[1:-1])
                break
            i += 1
    return value


def _check_yaml_scalar(val: str) -> str | None:
    val = val.strip()
    if not val:
        return None
    if val[0] == "'":
        i = 1
        while i < len(val):
            if val[i] == "'":
                if i + 1 < len(val) and val[i + 1] == "'":
                    i += 2
                    continue
                rest = val[i + 1 :].strip()
                if rest and not rest.startswith("#"):
                    return f"trailing characters after single-quoted scalar: {val!r}"
                return None
            i += 1
        return f"unterminated single-quoted scalar: {val!r}"
    if val[0] == '"':
        i = 1
        while i < len(val):
            if val[i] == "\\" and i + 1 < len(val):
                i += 2
                continue
            if val[i] == '"':
                rest = val[i + 1 :].strip()
                if rest and not rest.startswith("#"):
                    return f"trailing characters after double-quoted scalar: {val!r}"
                return None
            i += 1
        return f"unterminated double-quoted scalar: {val!r}"
    if val[0] == "[":
        in_q = ""
        esc = False
        depth = 0
        end_idx = -1
        for idx, ch in enumerate(val):
            if esc:
                esc = False
                continue
            if in_q:
                if in_q == '"' and ch == "\\":
                    esc = True
                elif ch == in_q:
                    in_q = ""
                continue
            if ch in ("'", '"') and val[:idx].rstrip().endswith(("[", ",")):
                in_q = ch
            elif ch == "[":
                depth += 1
            elif ch == "]":
                depth -= 1
                if depth == 0:
                    end_idx = idx
                    break
        if depth != 0 or end_idx < 0:
            return f"unterminated flow sequence: {val!r}"
        rest = val[end_idx + 1 :].strip()
        if rest and not rest.startswith("#"):
            return f"trailing characters after flow sequence: {val!r}"
        return None
    if val[0] in "{}|>!*&%@`":
        return f"unsupported YAML indicator at start of scalar: {val!r}"
    plain = re.split(r"[ \t]+#", val, maxsplit=1)[0].rstrip()
    if re.search(r":[ \t]", plain) or plain.endswith(":"):
        return f"unquoted colon in plain YAML scalar: {val!r}"
    return None


def validate_frontmatter_yaml(frontmatter: str) -> list[str]:
    """Validate formal-page frontmatter against the supported YAML 1.2 subset."""
    errors: list[str] = []
    in_block_seq = False
    seen: set[str] = set()
    for lineno, raw_line in enumerate(frontmatter.splitlines(), 1):
        stripped = raw_line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if raw_line.startswith((" ", "\t")):
            if not in_block_seq:
                errors.append(f"line {lineno}: unexpected indentation outside block sequence")
                continue
            m_item = re.fullmatch(r"[ \t]+-[ \t]*(.*)", raw_line)
            if not m_item:
                errors.append(f"line {lineno}: invalid block sequence item")
                continue
            err = _check_yaml_scalar(m_item.group(1))
            if err:
                errors.append(f"line {lineno}: {err}")
            continue
        m_kv = re.fullmatch(r"([A-Za-z_][A-Za-z0-9_-]*):(?:[ \t]+(.*)|[ \t]*)", raw_line)
        if not m_kv:
            errors.append(f"line {lineno}: invalid mapping entry")
            in_block_seq = False
            continue
        key = m_kv[1]
        if key in seen:
            errors.append(f"line {lineno}: duplicate frontmatter key {key!r}")
        seen.add(key)
        val = (m_kv.group(2) or "").strip()
        if not val or val.startswith("#"):
            in_block_seq = True
            continue
        in_block_seq = False
        err = _check_yaml_scalar(val)
        if err:
            errors.append(f"line {lineno}: {err}")
    return errors


def checked_frontmatter(text: str, path: str) -> str:
    fm = extract_frontmatter(text)
    if fm is None:
        raise ValueError(f"{path}: missing or malformed frontmatter")
    errors = validate_frontmatter_yaml(fm)
    if errors:
        raise ValueError(f"{path}: " + "; ".join(errors))
    return fm


def frontmatter_value(frontmatter: str, key: str) -> str | None:
    match = re.search(rf"^{re.escape(key)}:[ \t]*(.*)$", frontmatter, flags=re.M)
    if not match:
        return None
    value = match.group(1).strip()
    if not value:
        items = []
        for line in frontmatter[match.end():].splitlines()[1:]:
            if not line.strip():
                continue
            item = re.fullmatch(r"[ \t]+-[ \t]+(.+)", line)
            if not item:
                break
            items.append(item.group(1).strip())
        if items:
            return "[" + ", ".join(items) + "]"
    return unquote_yaml_scalar(value)


def parse_sources(frontmatter: str) -> list[str]:
    """Accept the Wiki's inline lists and indented block lists, fail on ambiguity."""
    matches = list(re.finditer(r"^sources:[ \t]*(.*)$", frontmatter, re.M))
    if len(matches) != 1:
        raise ValueError("expected exactly one sources field")
    match = matches[0]
    value = match.group(1).strip()
    if not value:
        block = re.split(r"^[^ \t\n]", frontmatter[match.end():], maxsplit=1, flags=re.M)[0]
        lines = [line for line in block.splitlines() if line.strip()]
        items = [re.fullmatch(r"[ \t]+-[ \t]+(\S.*)", line) for line in lines]
        if not items or any(item is None for item in items):
            raise ValueError("invalid sources block list")
        result = []
        for item in items:
            scalar = item[1].strip()
            if scalar[:1] in {"'", '"'}:
                if len(scalar) < 2 or scalar[-1] != scalar[0]:
                    raise ValueError("invalid quoted source item")
                scalar = scalar[1:-1]
            if not scalar or any(char in scalar for char in "[]{}\n"):
                raise ValueError("invalid source item")
            result.append(scalar)
        return result
    elif not (value.startswith("[") and value.endswith("]")):
        raise ValueError("sources must be a list")
    value = frontmatter_value(frontmatter, "sources") or ""
    # Wiki source identifiers are plain strings or quoted strings. Unsupported
    # YAML constructs fail explicitly rather than silently changing an edge.
    token = r'''(?:'[^'\n]+'|"[^"\n]+"|[^\s,\[\]{}'"#]+)'''
    if not re.fullmatch(r"\[\s*(?:" + token + r"(?:\s*,\s*" + token + r")*)?\s*\]", value):
        raise ValueError("invalid or unsupported source list")
    items = re.findall(token, value[1:-1])
    return [item[1:-1] if item[:1] in {"'", '"'} else item for item in items]


def source_key(value: str) -> str:
    """Only the optional docs: wrapper is interchangeable for HTTP(S) URLs."""
    url = value.removeprefix("docs:")
    return url if url.startswith(("https://", "http://")) else value


def parse_relations(text: str) -> tuple[dict[str, list[str]], list[dict[str, str]]]:
    """Read all typed sections, preserving order and reporting malformed rows."""
    relations: dict[str, list[str]] = {}
    issues = []
    prose = re.sub(r"<!--.*?-->", "", strip_code(FRONTMATTER.sub("", text, count=1)), flags=re.S)
    in_section = False
    for line in prose.splitlines():
        if re.match(r"^#{1,2}[ \t]+", line):
            in_section = bool(re.fullmatch(r"##[ \t]+Relations[ \t]*", line))
            continue
        row = line.strip()
        if not in_section or not row or row.startswith("#"):
            continue
        item = re.fullmatch(r"-[ \t]+([a-z_]+)[ \t]*:[ \t]*(.*)", row)
        if not item:
            issues.append(dict(code="invalid_relation_format", message="Expected '- key: value'", line=row))
            continue
        key, value = item.groups()
        if key not in ALLOWED_RELATION_KEYS:
            issues.append(dict(code="unregistered_relation_key", message="Unknown relation key", key=key))
            continue
        if key in relations:
            issues.append(dict(code="duplicate_relation_key", message="Merge repeated relation keys", key=key))
        if not RELATION_VALUE_PATTERN.fullmatch(value):
            issues.append(dict(code="invalid_relation_value", message="Expected [] or comma-separated wikilinks", value=value))
            continue
        targets = relations.setdefault(key, [])
        for link in re.findall(r"\[\[([^\]]+)\]\]", value):
            target = link.split("|", 1)[0].split("#", 1)[0].strip()
            if not target:
                issues.append(dict(code="invalid_relation_value", message="Expected a page target", value=value))
            elif target not in targets:
                targets.append(target)
    return relations, issues


def extract_relations(text: str, path: str = "") -> dict[str, list[str]]:
    relations, issues = parse_relations(text)
    for issue in issues:
        if issue["code"] != "duplicate_relation_key":
            raise ValueError(f"{path}: invalid Relations line: {issue}")
    return relations


def navigation_lines(text: str) -> list[str]:
    """Mask code blocks and comments without shifting original line numbers."""
    visible = strip_code(text, strip_inline=False, keep_lines=True)
    return re.sub(r"<!--.*?-->", lambda m: "\n" * m[0].count("\n"), visible, flags=re.S).splitlines()


def sync_topic_header(text: str, count: int) -> str:
    updated = frontmatter_value(extract_frontmatter(text) or "", "updated")
    output = text.splitlines(keepends=True)
    for i, line in enumerate(navigation_lines(text)):
        match = re.fullmatch(r"> Last updated: (\d{4}-\d{2}-\d{2}) \| Indexed pages: \d+", line)
        if match and output[i].rstrip("\r\n") == line:
            header = f"> Last updated: {updated or match[1]} | Indexed pages: {count}"
            output[i] = header + output[i][len(line):]
            break
    return "".join(output)


def sync_chapter_route(text: str) -> str:
    """Derive H2 navigation and retain explicitly selected, still-live subheadings."""
    prefix = "章节路由："
    if prefix not in text and len(text.encode()) <= 15 * 1024:
        return text
    headings = []
    lines = navigation_lines(text)
    for i, line in enumerate(lines):
        match = re.match(r"^(#{1,6})[ \t]+(.+)", line)
        if match:
            title = re.sub(r"[ \t]+#+[ \t]*$", "", match[2]).replace("`", "").strip()
            headings.append((i, len(match[1]), title))
    summaries = [i for i, depth, title in headings if depth == 2 and title == "Summary"]
    if len(summaries) != 1:
        return text
    start = summaries[0]
    end = next((i for i, depth, _ in headings if i > start and depth <= 2), len(lines))
    existing = [i for i in range(start + 1, end) if lines[i].startswith(prefix)]
    if len(existing) > 1:
        raise ValueError("Multiple chapter routes in Summary")
    output = text.splitlines(keepends=True)
    selected = set()
    if existing:
        original = output[existing[0]].rstrip("\r\n")
        old = original[len(prefix):].strip()
        if original != lines[existing[0]] or not re.fullmatch(r"`[^`]+`(?: · `[^`]+`)*", old):
            raise ValueError("Chapter route has non-generated text")
        selected = set(re.findall(r"`([^`]+)`", old))
    elif len(text.encode()) <= 15 * 1024:
        return text
    titles = [title for i, depth, title in headings if i > start and
              (depth == 2 or (depth > 2 and title in selected))]
    if not titles:
        return text
    row = prefix + " · ".join(f"`{title}`" for title in titles) + "\n"
    if existing:
        output[existing[0]] = row
    else:
        output.insert(end, ("" if not lines[end - 1].strip() else "\n") + row + "\n")
    return "".join(output)
