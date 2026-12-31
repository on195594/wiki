"""Shared parsing of the Wiki Markdown conventions. No repository I/O."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
import re

FRONTMATTER = re.compile(r"^---[ \t]*\n(.*?)\n---[ \t]*(?:\n|$)", re.S)
ALLOWED_RELATION_KEYS = {"depends_on", "refines", "conflicts_with", "supersedes", "related"}
RELATION_VALUE_PATTERN = re.compile(r"^(\[\]|\[\[[^\]]+\]\](?:\s*,\s*\[\[[^\]]+\]\])*)$")


@dataclass(frozen=True, slots=True)
class YamlListItem:
    raw_text: str
    quoted: bool
    in_multi_item_flow: bool = False


def parse_iso_date(value: str) -> date | None:
    """Parse a plain YYYY-MM-DD date, rejecting compact and ISO-week forms."""
    stripped = value.strip()
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", stripped):
        return None
    try:
        return date.fromisoformat(stripped)
    except ValueError:
        return None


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


def _strip_yaml_comment(value: str) -> str:
    """Strip an unquoted YAML trailing comment without disturbing URL #fragments."""
    quote = ""
    escaped = False
    idx = 0
    while idx < len(value):
        ch = value[idx]
        if escaped:
            escaped = False
            idx += 1
            continue
        if quote == '"' and ch == "\\":
            escaped = True
            idx += 1
            continue
        if quote == "'":
            if ch == "'":
                if idx + 1 < len(value) and value[idx + 1] == "'":
                    idx += 2
                    continue
                quote = ""
            idx += 1
            continue
        if quote == '"':
            if ch == '"':
                quote = ""
            idx += 1
            continue
        if ch in ("'", '"') and (idx == 0 or value[idx - 1] in (" ", "\t", "[", ",")):
            quote = ch
            idx += 1
            continue
        if ch == "#" and (idx == 0 or value[idx - 1] in (" ", "\t")):
            return value[:idx].strip()
        idx += 1
    return value.strip()


def _parse_yaml_scalar_token(raw_item: str) -> tuple[str, bool]:
    """Parse one trimmed YAML scalar item, returning (unquoted_text, was_quoted)."""
    if len(raw_item) >= 2 and raw_item[0] == raw_item[-1] and raw_item[0] in ("'", '"'):
        return unquote_yaml_scalar(raw_item), True
    return raw_item, False


def _parse_flow_sequence(raw_value: str, *, field_name: str) -> tuple[tuple[YamlListItem, ...], str | None]:
    """Parse inline `[a, "b, Inc.", c]` list without third-party YAML libraries."""
    val = _strip_yaml_comment(raw_value)
    if not (val.startswith("[") and val.endswith("]")):
        return (), f"{field_name} flow value must be enclosed in [...], got: {raw_value!r}"
    inner = val[1:-1]
    if not inner.strip():
        return (), None

    raw_segments: list[str] = []
    buf: list[str] = []
    quote = ""
    escaped = False
    for ch in inner:
        if escaped:
            buf.append(ch)
            escaped = False
            continue
        if quote == '"' and ch == "\\":
            buf.append(ch)
            escaped = True
            continue
        if quote:
            buf.append(ch)
            if ch == quote:
                quote = ""
            continue
        if ch in ("'", '"') and all(s.isspace() for s in buf):
            quote = ch
            buf.append(ch)
            continue
        if ch in ("[", "{"):
            return (), f"nested collection is not allowed in {field_name}: {raw_value!r}"
        if ch == ",":
            raw_segments.append("".join(buf))
            buf = []
            continue
        buf.append(ch)

    if quote:
        return (), f"unclosed quote in {field_name} flow list: {raw_value!r}"
    if (last_segment := "".join(buf)).strip():
        raw_segments.append(last_segment)

    multi = len(raw_segments) > 1
    tokens: list[YamlListItem] = []
    for seg in raw_segments:
        trimmed = seg.strip()
        if not trimmed:
            tokens.append(YamlListItem(raw_text="", quoted=False, in_multi_item_flow=multi))
            continue
        if trimmed[0] in ("'", '"') and (len(trimmed) < 2 or trimmed[-1] != trimmed[0]):
            return (), f"mismatched quote in {field_name} item: {trimmed!r}"
        text, was_quoted = _parse_yaml_scalar_token(trimmed)
        tokens.append(YamlListItem(raw_text=text, quoted=was_quoted, in_multi_item_flow=multi))
    return tuple(tokens), None


def parse_yaml_list(frontmatter: str, key: str) -> tuple[tuple[YamlListItem, ...], str | None]:
    """Parse an inline flow sequence or indented block sequence for one frontmatter key."""
    match = re.search(rf"^{re.escape(key)}:[ \t]*(.*)$", frontmatter, re.M)
    if not match:
        return (), None
    inline = _strip_yaml_comment(match.group(1))
    if inline:
        return _parse_flow_sequence(inline, field_name=key)
    tokens: list[YamlListItem] = []
    for line in frontmatter[match.end():].splitlines()[1:]:
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if not line.startswith((" ", "\t")):
            break
        item = re.fullmatch(r"[ \t]+-[ \t]*(.*)", line)
        if not item:
            return (), f"invalid {key} block list"
        trimmed = _strip_yaml_comment(item.group(1))
        if trimmed and trimmed[0] in ("'", '"') and (len(trimmed) < 2 or trimmed[-1] != trimmed[0]):
            return (), f"mismatched quote in {key} item: {trimmed!r}"
        if trimmed:
            text, was_quoted = _parse_yaml_scalar_token(trimmed)
            tokens.append(YamlListItem(raw_text=text, quoted=was_quoted, in_multi_item_flow=False))
        else:
            tokens.append(YamlListItem(raw_text="", quoted=False, in_multi_item_flow=False))
    return tuple(tokens), None


def parse_inline_list(value: str) -> list[str]:
    value = _strip_yaml_comment(value)
    if not value:
        return []
    if value.startswith("[") and value.endswith("]"):
        items, error = _parse_flow_sequence(value, field_name="list")
        if error is None:
            return [item.raw_text for item in items if item.raw_text]
        return [item.strip().strip("'\"") for item in value.strip("[]").split(",") if item.strip()]
    return [unquote_yaml_scalar(value)]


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
    value = _strip_yaml_comment(match.group(1))
    if not value:
        items = []
        for line in frontmatter[match.end():].splitlines()[1:]:
            stripped = line.strip()
            if not stripped or stripped.startswith("#"):
                continue
            item = re.fullmatch(r"[ \t]+-[ \t]+(.+)", line)
            if not item:
                break
            item_val = _strip_yaml_comment(item.group(1))
            if item_val:
                items.append(item_val)
        if items:
            return "[" + ", ".join(items) + "]"
    return unquote_yaml_scalar(value)


def parse_sources(frontmatter: str) -> list[str]:
    """Accept the Wiki's inline lists and indented block lists, fail on ambiguity."""
    matches = list(re.finditer(r"^sources:[ \t]*(.*)$", frontmatter, re.M))
    if len(matches) != 1:
        raise ValueError("expected exactly one sources field")
    inline = _strip_yaml_comment(matches[0].group(1))
    if inline and not (inline.startswith("[") and inline.endswith("]")):
        raise ValueError("sources must be a list")
    items, error = parse_yaml_list(frontmatter, "sources")
    if error:
        raise ValueError(error)
    if not inline and not items:
        raise ValueError("invalid sources block list")
    result = []
    for item in items:
        scalar = item.raw_text
        if not scalar or any(char in scalar for char in "[]{}\n"):
            raise ValueError("invalid source item")
        if inline and not item.quoted and any(char.isspace() or char in "'\"" for char in scalar):
            raise ValueError("invalid or unsupported source list")
        result.append(scalar)
    return result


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
