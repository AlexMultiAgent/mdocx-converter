"""Smoke-test a built .difypkg through the official Dify plugin CLI.

The package is loaded with ``dify plugin run <pkg> -m stdio -r json`` and
the ``md_to_docx`` and ``mermaid_converter`` tools are invoked over the CLI's
stdio JSON protocol. The cases exercise deterministic error paths and one
minimal conversion that keeps Mermaid disabled, so the job does not depend on
the Mermaid Ink service. The CLI's local runtime requires Linux (it bootstraps
the plugin virtual environment as ``.venv/bin/python``), so the script runs in
the ``Package smoke`` CI job on ubuntu-latest rather than on Windows.

Usage:
    python scripts/smoke_package.py dist/MD2Docx.difypkg
"""

from __future__ import annotations

import argparse
import base64
import binascii
import json
import math
import os
import queue
import shutil
import signal
import subprocess
import sys
import threading
import time
from collections import deque
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Self, TextIO

PROVIDER = "md2docx"
DEFAULT_TIMEOUT = 300.0
STDERR_TAIL_LINES = 40
DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
_EMPTY_MARKDOWN_MESSAGE = "markdown_content is empty"
_EMPTY_MARKDOWN_TEXT = (
    "Error: markdown_content is empty. Please provide Markdown text to convert."
)
_IMAGE_LIMIT_MESSAGE = (
    "markdown_content contains 5001 image references, exceeding the "
    "5000-image limit. Embed fewer images or embed them as data: URIs."
)
_IMAGE_LIMIT_TEXT = f"Error: {_IMAGE_LIMIT_MESSAGE}"


class SmokeError(Exception):
    """The package smoke test failed."""


@dataclass(frozen=True)
class SmokeCase:
    """One tool invocation with its pinned expected result."""

    name: str
    tool: str
    tool_parameters: dict[str, Any]
    expected_types: tuple[str, ...]
    expected_json: dict[str, Any] | None = None
    json_must_contain: dict[str, Any] = field(default_factory=dict)
    expected_text: str | None = None
    text_prefix: str | None = None
    text_contains: tuple[str, ...] = ()
    expect_docx: bool = False


CASES: tuple[SmokeCase, ...] = (
    SmokeCase(
        name="md-to-docx-empty-markdown",
        tool="md_to_docx",
        tool_parameters={"markdown_content": "   "},
        expected_types=("json", "text"),
        expected_json={
            "status": "error",
            "stage": "validation",
            "message": _EMPTY_MARKDOWN_MESSAGE,
        },
        expected_text=_EMPTY_MARKDOWN_TEXT,
    ),
    SmokeCase(
        name="md-to-docx-image-limit",
        tool="md_to_docx",
        tool_parameters={
            "markdown_content": " ".join("![](image.png)" for _ in range(5001))
        },
        expected_types=("json", "text"),
        expected_json={
            "status": "error",
            "stage": "validation",
            "message": _IMAGE_LIMIT_MESSAGE,
        },
        expected_text=_IMAGE_LIMIT_TEXT,
    ),
    SmokeCase(
        name="md-to-docx-minimal-conversion",
        tool="md_to_docx",
        tool_parameters={
            "markdown_content": "# Smoke\n\nHello from the packaged plugin.\n",
            "title": "Smoke Test",
            "mermaid_enabled": "false",
            "style_profile": "technical",
        },
        expected_types=("text", "json", "blob"),
        json_must_contain={
            "status": "success",
            "stage": "complete",
            "file": "Smoke Test.docx",
            "warnings": [],
        },
        text_prefix="DOCX generated: Smoke Test.docx (",
        text_contains=("Style: technical | Language: english",),
        expect_docx=True,
    ),
    SmokeCase(
        name="mermaid-converter-empty-code",
        tool="mermaid_converter",
        tool_parameters={"mermaid_code": "   "},
        expected_types=("text",),
        expected_text="Error: mermaid_code is required",
    ),
)


def _message_parts(response: object, index: int) -> tuple[str, dict[str, Any]]:
    if not isinstance(response, dict):
        raise SmokeError(f"response {index} is not an object")
    kind = response.get("type")
    message = response.get("message")
    if not isinstance(kind, str) or not kind:
        raise SmokeError(f"response {index} has no message type")
    if not isinstance(message, dict):
        raise SmokeError(f"response {index} ({kind}) has no message object")
    return kind, message


def _docx_blob_meta(response: dict[str, Any], message: dict[str, Any], case: SmokeCase) -> None:
    meta = response.get("meta")
    if not isinstance(meta, dict):
        meta = message.get("meta")
    if not isinstance(meta, dict):
        raise SmokeError(f"{case.name}: blob message has no metadata")
    if meta.get("mime_type") != DOCX_MIME:
        raise SmokeError(f"{case.name}: blob mime_type is {meta.get('mime_type')!r}")
    expected_name = case.json_must_contain["file"]
    if meta.get("filename") != expected_name:
        raise SmokeError(f"{case.name}: blob filename is {meta.get('filename')!r}")


def _decode_blob_data(blob: str, case: SmokeCase) -> bytes:
    try:
        return base64.b64decode(blob, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise SmokeError(f"{case.name}: blob message is not valid base64: {exc}") from exc


def _validate_docx_blob_group(
    group_kind: str,
    payload: Any,
    case: SmokeCase,
) -> None:
    if group_kind == "blob":
        response, message = payload
        blob = message.get("blob")
        if not isinstance(blob, str) or not blob:
            raise SmokeError(f"{case.name}: blob message has no base64 blob")
        data = _decode_blob_data(blob, case)
    else:
        # The plugin runtime splits a blob into 8 KiB blob_chunk messages and
        # ends the stream with an empty chunk carrying end=True. Each chunk's
        # base64 is decoded on its own and the bytes are joined in sequence.
        chunks: list[dict[str, Any]] = []
        for index, (response, message) in enumerate(payload):
            blob_id = message.get("id")
            sequence = message.get("sequence")
            total_length = message.get("total_length")
            end = message.get("end")
            blob = message.get("blob")
            if not isinstance(blob_id, str) or not blob_id:
                raise SmokeError(f"{case.name}: blob chunk {index} has no id")
            if not isinstance(sequence, int) or isinstance(sequence, bool) or sequence < 0:
                raise SmokeError(f"{case.name}: blob chunk {index} has an invalid sequence")
            if not isinstance(total_length, int) or isinstance(total_length, bool) or total_length < 0:
                raise SmokeError(f"{case.name}: blob chunk {index} has an invalid total_length")
            if not isinstance(end, bool):
                raise SmokeError(f"{case.name}: blob chunk {index} has no end flag")
            if not isinstance(blob, str):
                raise SmokeError(f"{case.name}: blob chunk {index} has no base64 blob")
            chunks.append(
                {
                    "response": response,
                    "message": message,
                    "id": blob_id,
                    "sequence": sequence,
                    "total_length": total_length,
                    "end": end,
                    "blob": blob,
                }
            )
        if not chunks:
            raise SmokeError(f"{case.name}: blob stream has no chunks")
        if len({chunk["id"] for chunk in chunks}) != 1:
            raise SmokeError(f"{case.name}: blob chunks belong to different blob ids")
        if len({chunk["total_length"] for chunk in chunks}) != 1:
            raise SmokeError(f"{case.name}: blob chunks disagree on total_length")
        chunks.sort(key=lambda chunk: chunk["sequence"])
        if [chunk["sequence"] for chunk in chunks] != list(range(len(chunks))):
            raise SmokeError(f"{case.name}: blob chunk sequence has a gap or duplicate")
        if not chunks[-1]["end"] or any(chunk["end"] for chunk in chunks[:-1]):
            raise SmokeError(f"{case.name}: blob chunk end flag is inconsistent")
        decoded = bytearray()
        for chunk in chunks:
            decoded.extend(_decode_blob_data(chunk["blob"], case))
        if len(decoded) != chunks[0]["total_length"]:
            raise SmokeError(
                f"{case.name}: blob chunks total {len(decoded)} bytes, "
                f"expected {chunks[0]['total_length']}"
            )
        data = bytes(decoded)
        response, message = chunks[-1]["response"], chunks[-1]["message"]

    if not data.startswith(b"PK\x03\x04"):
        raise SmokeError(f"{case.name}: blob message is not a DOCX zip archive")
    _docx_blob_meta(response, message, case)


def _group_messages(
    responses: list[dict[str, Any]],
) -> list[tuple[str, Any]]:
    """Group consecutive blob_chunk messages into one logical blob."""
    groups: list[tuple[str, Any]] = []
    index = 0
    while index < len(responses):
        kind, message = _message_parts(responses[index], index)
        if kind == "blob_chunk":
            chunks = []
            while index < len(responses):
                chunk_kind, chunk_message = _message_parts(responses[index], index)
                if chunk_kind != "blob_chunk":
                    break
                chunks.append((responses[index], chunk_message))
                index += 1
            groups.append(("blob_chunks", chunks))
            continue
        groups.append((kind, (responses[index], message)))
        index += 1
    return groups


def validate_responses(
    responses: list[dict[str, Any]],
    case: SmokeCase,
) -> dict[str, Any]:
    """Validate one invocation's messages against the case expectations."""
    if not isinstance(responses, list):
        raise SmokeError(f"{case.name}: expected a list of responses")
    groups = _group_messages(responses)
    if len(groups) != len(case.expected_types):
        raise SmokeError(
            f"{case.name}: expected {len(case.expected_types)} response messages, "
            f"got {len(groups)}"
        )

    texts: list[str] = []
    json_objects: list[dict[str, Any]] = []
    blobs: list[tuple[str, Any]] = []

    for index, (kind, payload) in enumerate(groups):
        actual_kind = "blob" if kind == "blob_chunks" else kind
        if actual_kind != case.expected_types[index]:
            raise SmokeError(
                f"{case.name}: response {index} type is {actual_kind!r}, "
                f"expected {case.expected_types[index]!r}"
            )
        if kind == "text":
            response, message = payload
            value = message.get("text")
            if not isinstance(value, str):
                raise SmokeError(f"{case.name}: response {index} text message has no string text")
            texts.append(value)
        elif kind == "json":
            response, message = payload
            json_object = message.get("json_object")
            if not isinstance(json_object, dict):
                raise SmokeError(f"{case.name}: response {index} json message has no object")
            json_objects.append(json_object)
        elif kind in ("blob", "blob_chunks"):
            blobs.append((kind, payload))
        else:
            raise SmokeError(f"{case.name}: unexpected response message type: {kind}")

    if case.expected_json is not None:
        if json_objects[0] != case.expected_json:
            raise SmokeError(
                f"{case.name}: json message {json_objects[0]!r} "
                f"does not match {case.expected_json!r}"
            )
    for key, expected in case.json_must_contain.items():
        if key not in json_objects[0]:
            raise SmokeError(f"{case.name}: json message is missing {key}")
        if json_objects[0][key] != expected:
            raise SmokeError(
                f"{case.name}: json message {key} is {json_objects[0][key]!r}, "
                f"expected {expected!r}"
            )
    if case.json_must_contain.get("status") == "success":
        size_kb = json_objects[0].get("size_kb")
        if not isinstance(size_kb, (int, float)) or size_kb <= 0:
            raise SmokeError(f"{case.name}: json message has an invalid size_kb")

    if case.expected_text is not None and texts[0] != case.expected_text:
        raise SmokeError(
            f"{case.name}: text message does not match the expected text: {texts[0]!r}"
        )
    if case.text_prefix is not None and not texts[0].startswith(case.text_prefix):
        raise SmokeError(
            f"{case.name}: text message does not start with {case.text_prefix!r}: {texts[0]!r}"
        )
    for fragment in case.text_contains:
        if fragment not in texts[0]:
            raise SmokeError(f"{case.name}: text message is missing {fragment!r}")

    if case.expect_docx:
        if len(blobs) != 1:
            raise SmokeError(f"{case.name}: expected exactly 1 blob message")
        _validate_docx_blob_group(blobs[0][0], blobs[0][1], case)
    elif blobs:
        raise SmokeError(f"{case.name}: unexpected blob message")

    return {
        "name": case.name,
        "tool": case.tool,
        "types": list(case.expected_types),
        "file": json_objects[0].get("file") if json_objects else None,
    }


def _request_payload(invoke_id: str, case: SmokeCase) -> dict[str, Any]:
    return {
        "invoke_id": invoke_id,
        "type": "tool",
        "action": "invoke_tool",
        "request": {
            "provider": PROVIDER,
            "tool": case.tool,
            "credentials": {},
            "tool_parameters": dict(case.tool_parameters),
        },
    }


class _PluginRun:
    """A ``dify plugin run`` process driven over the stdio JSON protocol."""

    def __init__(self, cli: str, package: Path, *, timeout: float) -> None:
        self._timeout = timeout
        self._deadline = time.monotonic() + timeout
        popen_kwargs: dict[str, Any] = {}
        if os.name == "posix":
            popen_kwargs["start_new_session"] = True
        try:
            self._proc = subprocess.Popen(
                [cli, "plugin", "run", str(package), "-m", "stdio", "-r", "json"],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
                **popen_kwargs,
            )
        except OSError as exc:
            raise SmokeError(f"could not start the Dify plugin CLI: {exc}") from exc
        self._events: queue.Queue[tuple[str, str | None]] = queue.Queue()
        self._stderr_tail: deque[str] = deque(maxlen=STDERR_TAIL_LINES)
        self._stdout_tail: deque[str] = deque(maxlen=STDERR_TAIL_LINES)
        self._closed_streams = 0
        stdout = self._proc.stdout
        stderr = self._proc.stderr
        assert stdout is not None
        assert stderr is not None
        threading.Thread(target=self._pump, args=(stdout, "stdout"), daemon=True).start()
        threading.Thread(target=self._pump, args=(stderr, "stderr"), daemon=True).start()

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()

    def _pump(self, stream: TextIO, label: str) -> None:
        try:
            for line in stream:
                self._events.put((label, line.rstrip("\r\n")))
        finally:
            self._events.put((label, None))

    def _diagnostics(self) -> str:
        returncode = self._proc.poll()
        state = "running" if returncode is None else f"exited with code {returncode}"
        lines = list(self._stderr_tail)
        lines.extend(f"[stdout] {line}" for line in self._stdout_tail)
        if not lines:
            return f"CLI {state}; no output captured"
        return f"CLI {state}; output tail:\n" + "\n".join(lines)

    def _error(self, message: str) -> SmokeError:
        return SmokeError(f"{message}\n{self._diagnostics()}")

    @staticmethod
    def _error_text(event: dict[str, Any]) -> str:
        response = event.get("response")
        if isinstance(response, dict) and "error" in response:
            return str(response["error"])
        return repr(response)

    def _next_event(self) -> dict[str, Any]:
        exited_at: float | None = None
        while True:
            remaining = self._deadline - time.monotonic()
            if remaining <= 0:
                raise self._error(
                    f"timed out after {self._timeout:g}s waiting for the plugin CLI"
                )
            try:
                label, line = self._events.get(timeout=min(remaining, 0.2))
            except queue.Empty:
                if self._proc.poll() is not None:
                    if exited_at is None:
                        exited_at = time.monotonic()
                    elif time.monotonic() - exited_at >= 1.0:
                        raise self._error(
                            "the plugin CLI exited with code "
                            f"{self._proc.returncode} before responding"
                        ) from None
                continue
            if line is None:
                self._closed_streams += 1
                if self._closed_streams >= 2:
                    raise self._error("the plugin CLI closed its output before responding")
                continue
            if label == "stderr":
                self._stderr_tail.append(line)
                continue
            if not line.strip():
                continue
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                self._stdout_tail.append(line)
                continue
            if not isinstance(event, dict):
                self._stdout_tail.append(line)
                continue
            return event

    def wait_ready(self) -> None:
        while True:
            event = self._next_event()
            kind = event.get("type")
            if kind == "plugin_ready":
                return
            if kind == "error":
                raise self._error(f"the plugin CLI failed to start: {self._error_text(event)}")
            if kind == "info":
                continue
            raise self._error(f"unexpected event before plugin_ready: {event!r}")

    def invoke(self, invoke_id: str, case: SmokeCase) -> list[dict[str, Any]]:
        payload = _request_payload(invoke_id, case)
        stdin = self._proc.stdin
        if stdin is None:
            raise self._error("the plugin CLI has no stdin pipe")
        try:
            stdin.write(json.dumps(payload, ensure_ascii=False) + "\n")
            stdin.flush()
        except OSError as exc:
            raise self._error(f"could not send invocation {invoke_id}: {exc}") from exc

        responses: list[dict[str, Any]] = []
        while True:
            event = self._next_event()
            kind = event.get("type")
            if kind == "info":
                continue
            if kind == "error":
                raise self._error(f"the plugin CLI reported an error: {self._error_text(event)}")
            if kind not in ("plugin_response", "plugin_invoke_end"):
                raise self._error(f"unexpected plugin CLI event: {event!r}")
            event_id = event.get("invoke_id")
            if event_id != invoke_id:
                raise self._error(
                    f"received {kind} for unexpected invocation {event_id!r}"
                )
            if kind == "plugin_invoke_end":
                return responses
            response = event.get("response")
            if not isinstance(response, dict):
                raise self._error(f"plugin_response has no object response: {response!r}")
            responses.append(response)

    def _stop(self, *, force: bool = False) -> None:
        if os.name == "posix":
            signum = signal.SIGKILL if force else signal.SIGTERM
            try:
                os.killpg(self._proc.pid, signum)
            except ProcessLookupError:
                pass
            return
        if force:
            self._proc.kill()
        else:
            self._proc.terminate()

    def close(self) -> None:
        proc = self._proc
        if proc.stdin is not None:
            try:
                proc.stdin.close()
            except OSError:
                pass
        if proc.poll() is not None:
            return
        self._stop()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            self._stop(force=True)
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                pass


def run_smoke(
    cli: str,
    package: Path,
    *,
    timeout: float = DEFAULT_TIMEOUT,
    cases: Sequence[SmokeCase] = CASES,
) -> list[tuple[SmokeCase, dict[str, Any]]]:
    """Load the package and validate every smoke case in one CLI session."""
    results: list[tuple[SmokeCase, dict[str, Any]]] = []
    with _PluginRun(cli, package, timeout=timeout) as run:
        run.wait_ready()
        for index, case in enumerate(cases, start=1):
            try:
                responses = run.invoke(f"smoke-{index}", case)
                result = validate_responses(responses, case)
            except SmokeError as exc:
                raise SmokeError(f"{case.name}: {exc}") from exc
            results.append((case, result))
    return results


def main(argv: list[str] | None = None) -> int:
    description = (__doc__ or "Smoke-test a built .difypkg.").splitlines()[0]
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("package", type=Path, help="the built .difypkg to test")
    parser.add_argument("--cli", help="path to the Dify plugin CLI (default: dify on PATH)")
    parser.add_argument(
        "--timeout",
        type=float,
        default=DEFAULT_TIMEOUT,
        help=f"total timeout in seconds (default: {DEFAULT_TIMEOUT:g})",
    )
    args = parser.parse_args(argv)

    if not args.package.is_file():
        print(f"package not found: {args.package}", file=sys.stderr)
        return 2
    if not math.isfinite(args.timeout) or args.timeout <= 0:
        print("--timeout must be a positive number", file=sys.stderr)
        return 2

    cli = args.cli or shutil.which("dify")
    if not cli:
        print("Dify plugin CLI not found on PATH; install it or pass --cli", file=sys.stderr)
        return 2
    resolved_cli = shutil.which(cli) or cli
    if not Path(resolved_cli).is_file():
        print(f"Dify plugin CLI not found: {cli}", file=sys.stderr)
        return 2

    try:
        results = run_smoke(resolved_cli, args.package, timeout=args.timeout)
    except SmokeError as exc:
        print(f"package smoke test failed: {exc}", file=sys.stderr)
        return 1

    for case, result in results:
        print(f"  {case.name}: {case.tool} -> {', '.join(result['types'])}")
    print(f"package smoke test passed ({len(results)} invocations)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
