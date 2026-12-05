"""Minimal Valve Data Format (VDF) text parser for Steam config files."""

from __future__ import annotations

from typing import Any


def parse(text: str) -> dict[str, Any]:
    """Parse a text VDF document into nested dicts/strings."""
    tokens = _tokenize(text)
    index = 0

    def parse_value() -> Any:
        nonlocal index
        if index >= len(tokens):
            raise ValueError("Unexpected end of VDF")
        token = tokens[index]
        index += 1
        if token == "{":
            obj: dict[str, Any] = {}
            while index < len(tokens) and tokens[index] != "}":
                key = tokens[index]
                index += 1
                if key in {"{", "}"}:
                    raise ValueError(f"Expected key, got {key!r}")
                value = parse_value()
                # Duplicate keys: keep last (Steam often rewrites lists)
                obj[key] = value
            if index >= len(tokens) or tokens[index] != "}":
                raise ValueError("Unclosed VDF object")
            index += 1
            return obj
        return token

    if not tokens:
        return {}
    # Top-level is usually "root" { ... }
    root_key = tokens[index]
    index += 1
    root_value = parse_value()
    if index != len(tokens):
        # Some files have multiple roots; merge into one dict
        result: dict[str, Any] = {root_key: root_value}
        while index < len(tokens):
            key = tokens[index]
            index += 1
            result[key] = parse_value()
        return result
    return {root_key: root_value}


def parse_file(path: str) -> dict[str, Any]:
    with open(path, encoding="utf-8", errors="replace") as handle:
        return parse(handle.read())


def _tokenize(text: str) -> list[str]:
    tokens: list[str] = []
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if ch in " \t\r\n":
            i += 1
            continue
        if ch == "/" and i + 1 < n and text[i + 1] == "/":
            while i < n and text[i] not in "\r\n":
                i += 1
            continue
        if ch in "{}":
            tokens.append(ch)
            i += 1
            continue
        if ch == '"':
            i += 1
            start = i
            buf: list[str] = []
            while i < n:
                c = text[i]
                if c == "\\" and i + 1 < n:
                    buf.append(text[i + 1])
                    i += 2
                    continue
                if c == '"':
                    i += 1
                    break
                buf.append(c)
                i += 1
            tokens.append("".join(buf) if buf else text[start : i - 1])
            continue
        # Unquoted token
        start = i
        while i < n and text[i] not in ' \t\r\n{}"':
            i += 1
        tokens.append(text[start:i])
    return tokens
