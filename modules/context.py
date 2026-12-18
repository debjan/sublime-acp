"""Embedded prompt context: file mentions and selections as ACP content blocks."""

from __future__ import annotations

import mimetypes
import os
import re
from pathlib import Path
from typing import Any, NamedTuple
from urllib.parse import unquote, urlsplit
from urllib.request import url2pathname

from ..protocol import acp_log

# ``@path`` or ``@path:10-20``; ranges are 1-based and inclusive
_MENTION_RE = re.compile(r'(?<![\w@])@([^\s@:,]+)(?::(\d+)(?:-(\d+))?)?')

_MIME_OVERRIDES = {
    '.py': 'text/x-python',
    '.md': 'text/markdown',
    '.toml': 'text/x-toml',
}

# ``.sublime-*`` files are JSON, except for these other formats.
_SUBLIME_NON_JSON_SUFFIXES = {
    '.sublime-package',  # zip archive
    '.sublime-snippet',  # XML
    '.sublime-syntax',   # YAML
}

# Bytes inspected for a NUL to tell text from binary.
_SNIFF_BYTES = 4096


class Mention(NamedTuple):
    """One reference to file content.

    Attributes:
        path: Absolute path with the file resolved; use :func:`resolve_path` to
            turn a parsed mention into this form.
        start: 1-based first line, inclusive, or ``None`` for the whole file.
        end: 1-based last line, inclusive, or ``None`` for the whole file.
    """
    path: str
    start: int | None = None
    end: int | None = None


def parse_mentions(text: str) -> list[Mention]:
    """Extract ``@path`` and ``@path:10-20`` references from *text*."""
    found: list[Mention] = []
    for match in _MENTION_RE.finditer(text or ''):
        raw, first, last = match.groups()
        if first is None:
            found.append(Mention(raw))
            continue
        start = int(first)
        end = int(last) if last is not None else start
        if start < 1:
            continue
        if end < start:
            start, end = end, start
        found.append(Mention(raw, start, end))
    return found


def resolve_path(raw: str, base_dir: str) -> str | None:
    """Resolve a mention's path against *base_dir*."""
    expanded = os.path.expanduser(raw)
    candidate = Path(expanded) if os.path.isabs(expanded) else Path(base_dir) / expanded
    try:
        if not candidate.is_file():
            return None
        return str(candidate.resolve())
    except (OSError, RuntimeError) as exc:
        acp_log('context', f'cannot resolve mention {raw!r}: {exc}')
        return None


def guess_mime(path: str) -> str:
    """Return a MIME type for *path*, defaulting to ``text/plain``."""
    suffix = Path(path).suffix.lower()
    if override := _MIME_OVERRIDES.get(suffix):
        return override
    if suffix.startswith('.sublime-') and suffix not in _SUBLIME_NON_JSON_SUFFIXES:
        return 'application/json'
    guessed, _ = mimetypes.guess_type(path)
    return guessed or 'text/plain'


def file_uri(path: str, mention: Mention | None = None) -> str:
    """Return a ``file://`` URI for *path*."""
    try:
        uri = Path(path).resolve().as_uri()
    except ValueError:
        uri = 'file:///' + Path(path).as_posix().lstrip('/')
    if mention is not None and mention.start is not None:
        fragment = f'L{mention.start}'
        if mention.end is not None and mention.end != mention.start:
            fragment = f'{fragment}-L{mention.end}'
        uri = f'{uri}#{fragment}'
    return uri


def read_text(path: str, limit: int) -> tuple[str | None, bool]:
    """Read at most *limit* bytes of *path* as UTF-8."""
    try:
        with open(path, 'rb') as handle:
            head = handle.read(_SNIFF_BYTES)
            if b'\x00' in head:
                return None, False
            chunk = head + handle.read(max(0, limit - len(head)))
            truncated = bool(handle.read(1))
    except OSError as exc:
        acp_log('context', f'cannot read {path!r}: {exc}')
        return None, False
    return chunk.decode('utf-8', 'replace'), truncated


def _read_lines(path: str, start: int, end: int) -> tuple[str | None, bool]:
    """Read lines *start*..*end* of *path* (1-based, inclusive)."""
    try:
        with open(path, 'rb') as handle:
            if b'\x00' in handle.read(_SNIFF_BYTES):
                return None, False
    except OSError as exc:
        acp_log('context', f'cannot read {path!r}: {exc}')
        return None, False
    lines: list[str] = []
    after = False
    try:
        with open(path, encoding='utf-8', errors='replace', newline='') as handle:
            for number, line in enumerate(handle, 1):
                if number < start:
                    continue
                if number > end:
                    after = True
                    break
                lines.append(line)
    except OSError as exc:
        acp_log('context', f'cannot read {path!r}: {exc}')
        return None, False
    return ''.join(lines), start > 1 or after


def slice_lines(text: str, start: int, end: int) -> tuple[str, bool]:
    """Return lines *start*..*end* of *text* (1-based, inclusive)."""
    lines = text.splitlines(True)
    sliced = ''.join(lines[start - 1:end])
    return sliced, start > 1 or end < len(lines)


def _utf8_len(text: str) -> int:
    """Return the UTF-8 encoded size of *text*."""
    return len(text.encode('utf-8', 'replace'))


def _resource_block(uri: str, mime: str, text: str) -> dict[str, Any]:
    """Return a ``resource`` content block carrying *text*."""
    return {
        'type': 'resource',
        'resource': {'uri': uri, 'mimeType': mime, 'text': text},
    }


def _link_block(path: str, mime: str, size: int) -> dict[str, Any]:
    """Return a ``resource_link`` content block for *path*."""
    return {
        'type': 'resource_link',
        'uri': file_uri(path),
        'name': os.path.basename(path),
        'mimeType': mime,
        'size': size,
    }


def _partial_note(path: str, start: int, end: int) -> dict[str, Any]:
    """Return a text block stating that the attached resource is partial."""
    name = os.path.basename(path)
    if start == end:
        note = f'Only line {start} of {name} is attached; '
    else:
        note = f'Only lines {start}-{end} of {name} are attached; '
    return {
        'type': 'text',
        'text': f'{note}the rest of the file is not included.',
    }


def _blocks_for_mention(
    mention: Mention,
    override: str | None,
    per_block: int,
    remaining: int,
) -> list[dict[str, Any]]:
    """Build the content blocks for one mention."""
    path = mention.path
    mime = guess_mime(path)
    budget = min(per_block, remaining)
    try:
        size = _utf8_len(override) if override is not None else os.path.getsize(path)
    except OSError as exc:
        acp_log('context', f'cannot stat {path!r}: {exc}')
        return []

    if mention.start is None:
        if size > budget:
            return [_link_block(path, mime, size)]
        body: str | None = override
        if body is None:
            body, _ = read_text(path, budget)
            if body is None:
                return [_link_block(path, mime, size)]
        return [_resource_block(file_uri(path), mime, body)]

    if override is not None:
        body, partial = slice_lines(override, mention.start, mention.end or mention.start)
    else:
        body, partial = _read_lines(path, mention.start, mention.end or mention.start)
        if body is None:
            return [_link_block(path, mime, size)]

    if not body or _utf8_len(body) > budget:
        return [_link_block(path, mime, size)]
    blocks: list[dict[str, Any]] = []
    if partial:
        blocks.append(_partial_note(path, mention.start, mention.end or mention.start))
    blocks.append(_resource_block(file_uri(path, mention), mime, body))
    return blocks


def blocks_for(
    mentions: list[Mention],
    *,
    per_block: int,
    total: int,
    overrides: dict[str, str] | None = None,
) -> list[dict[str, Any]]:
    """Build ``resource`` / ``resource_link`` blocks for *mentions*.

    A mention becomes, in order of preference:

    * a ``resource`` block with the whole file text, when the file is a
      readable text file no larger than *per_block*;
    * a ``resource`` block with only the requested lines (``#L10-L20`` URI
      fragment plus a leading text block stating that the content is partial)
      when the mention has a range;
    * a ``resource_link`` block with ``mimeType`` and ``size`` for binaries,
      unreadable files and content that does not fit the budget.

    Mentions are deduplicated by ``(path, start, end)``, and a whole-file
    mention subsumes any range mention of the same path. The *total* budget is
    spent in mention order; anything past it becomes a link rather than being
    silently truncated.

    Args:
        mentions: Resolved mentions, in the order they should be attached.
        per_block: Byte ceiling for one block's text.
        total: Byte ceiling for all blocks of this turn.
        overrides: Live buffer text keyed by absolute path, for files with
            unsaved changes. Main thread only, since callers gather it through
            the Sublime API.

    Returns:
        Content blocks ready for a ``session/prompt`` payload.
    """
    blocks: list[dict[str, Any]] = []
    spent = 0
    seen: set[tuple[str, int | None, int | None]] = set()
    whole = {m.path for m in mentions if m.start is None}
    for mention in mentions:
        key = (mention.path, mention.start, mention.end)
        if key in seen:
            continue
        seen.add(key)
        if mention.start is not None and mention.path in whole:
            continue
        produced = _blocks_for_mention(
            mention, (overrides or {}).get(mention.path),
            per_block=per_block, remaining=total - spent,
        )
        for block in produced:
            text = (block.get('resource') or {}).get('text') or block.get('text') or ''
            spent += _utf8_len(text)
        blocks.extend(produced)
    if blocks:
        acp_log('context', f'attached {len(blocks)} block(s), {spent} bytes of context')
    return blocks


def _attachment_link(uri: str, base_dir: str | None) -> tuple[str, str] | None:
    """Return ``(label, href)`` for a file URI, relative to *base_dir*."""
    parsed = urlsplit(uri)
    if parsed.scheme != 'file':
        return None
    raw_path = unquote(parsed.path)
    if parsed.netloc and parsed.netloc != 'localhost':
        raw_path = f'//{parsed.netloc}{raw_path}'
    try:
        resolved = Path(url2pathname(raw_path)).resolve()
    except (OSError, RuntimeError):
        return None
    if not resolved.is_file():
        return None
    label = resolved.as_posix()
    if base_dir:
        try:
            label = resolved.relative_to(Path(base_dir).resolve()).as_posix()
        except (OSError, RuntimeError, ValueError):
            label = resolved.as_posix()
    href = f'{label}#{parsed.fragment}' if parsed.fragment else label
    return label, href


def format_attached_blocks(blocks: list[dict[str, Any]],
                           base_dir: str | None = None) -> str:
    """Return an ``**Attached:**`` markdown list of *blocks* for the output view."""
    items: list[str] = []
    for block in blocks:
        kind = block.get('type')
        if kind == 'text':
            continue
        if kind == 'resource_link':
            resource = block
            uri = str(block.get('uri') or '')
        elif kind == 'resource':
            resource = block.get('resource') or {}
            uri = str(resource.get('uri') or '')
        else:
            continue
        link = _attachment_link(uri, base_dir)
        if link is None:
            name = str(block.get('name') or uri or 'link')
            items.append(f'- {name}')
            continue
        label, href = link
        item = f'- [{label}]({href})'
        if kind == 'resource' and '#' not in uri:
            text = str(resource.get('text') or '')
            item += f' ({len(text.splitlines())} lines)'
        items.append(item)
    if not items:
        return ''
    return '**Attached:**\n\n' + '\n'.join(items)
