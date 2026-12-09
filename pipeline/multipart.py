"""Reads a multipart/form-data body in memory (POST /comparisons; the run service has a copy for /inbox),
with the standard library: no python-multipart, and no temporary files."""

from __future__ import annotations

from dataclasses import dataclass, field
from email import policy
from email.parser import BytesParser


@dataclass
class Form:
    files: list[tuple[str, bytes]] = field(default_factory=list)  # (file name, content) of the file fields, in order
    file_fields: list[str] = field(default_factory=list)  # each file's field name ("old", "new"), in the same order
    fields: dict[str, str] = field(default_factory=dict)  # the other fields, as text


def parse_form(body: bytes, content_type: str) -> Form:
    """Raises ValueError when the body is not multipart/form-data."""
    if not content_type.lower().startswith("multipart/form-data"):
        raise ValueError("expected multipart/form-data")
    message = BytesParser(policy=policy.HTTP).parsebytes(
        f"Content-Type: {content_type}\r\nMIME-Version: 1.0\r\n\r\n".encode() + body
    )
    if not message.is_multipart():
        raise ValueError("not a multipart body")
    form = Form()
    for part in message.iter_parts():
        name = part.get_param("name", header="content-disposition")
        data = part.get_payload(decode=True) or b""
        filename = part.get_filename()
        if filename is not None:
            form.files.append((filename, data))
            form.file_fields.append(name if isinstance(name, str) else "")
        elif isinstance(name, str):
            form.fields[name] = data.decode("utf-8", errors="replace")
    return form
