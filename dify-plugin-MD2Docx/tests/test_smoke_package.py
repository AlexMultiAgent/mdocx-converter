from __future__ import annotations

import base64
import importlib.util
import sys
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))


def _load_smoke_module() -> Any:
    path = ROOT / "scripts" / "smoke_package.py"
    spec = importlib.util.spec_from_file_location("smoke_package", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


smoke: Any = _load_smoke_module()


def _make_responses(case: Any) -> list[dict[str, Any]]:
    responses: list[dict[str, Any]] = []
    for kind in case.expected_types:
        if kind == "text":
            text = case.expected_text
            if text is None:
                text = case.text_prefix + "10.7 KB)\n" + "\n".join(case.text_contains)
            responses.append({"type": "text", "message": {"text": text}, "meta": None})
        elif kind == "json":
            if case.expected_json is not None:
                json_object = dict(case.expected_json)
            else:
                json_object = {"size_kb": 10.7, **case.json_must_contain}
            responses.append(
                {"type": "json", "message": {"json_object": json_object}, "meta": None}
            )
        elif kind == "blob":
            data = b"PK\x03\x04" + b"rest-of-the-docx"
            responses.append(
                {
                    "type": "blob",
                    "message": {"blob": base64.b64encode(data).decode("ascii")},
                    "meta": {
                        "mime_type": smoke.DOCX_MIME,
                        "filename": case.json_must_contain["file"],
                    },
                }
            )
    return responses


def _tool_for(case: Any):
    if case.tool == "md_to_docx":
        from md2docx import Md2DocxTool

        return Md2DocxTool.from_credentials({})
    from mermaid_converter import MermaidConverterTool

    return MermaidConverterTool.from_credentials({})


def test_smoke_cases_cover_deterministic_paths():
    assert [case.name for case in smoke.CASES] == [
        "md-to-docx-empty-markdown",
        "md-to-docx-image-limit",
        "md-to-docx-minimal-conversion",
        "mermaid-converter-empty-code",
    ]


@pytest.mark.parametrize("case", smoke.CASES, ids=lambda case: case.name)
def test_smoke_cases_match_the_installed_tool(case):
    tool = _tool_for(case)
    messages = list(tool.invoke(dict(case.tool_parameters)))
    responses = [message.model_dump(mode="json") for message in messages]

    result = smoke.validate_responses(responses, case)

    assert result["name"] == case.name
    assert result["tool"] == case.tool
    assert result["types"] == list(case.expected_types)


@pytest.mark.parametrize("case", smoke.CASES, ids=lambda case: case.name)
def test_valid_responses_are_accepted(case):
    responses = _make_responses(case)

    result = smoke.validate_responses(responses, case)

    assert result["name"] == case.name


def test_wrong_message_count_is_rejected():
    case = smoke.CASES[0]
    responses = _make_responses(case)
    responses.pop()

    with pytest.raises(smoke.SmokeError, match="expected 2 response messages"):
        smoke.validate_responses(responses, case)


def test_unexpected_message_type_is_rejected():
    case = smoke.CASES[0]
    responses = _make_responses(case)
    responses[0] = {"type": "image", "message": {}, "meta": None}

    with pytest.raises(smoke.SmokeError, match="type is 'image'"):
        smoke.validate_responses(responses, case)


def test_error_json_mismatch_is_rejected():
    case = smoke.CASES[0]
    responses = _make_responses(case)
    responses[0]["message"]["json_object"]["stage"] = "pandoc_conversion"

    with pytest.raises(smoke.SmokeError, match="does not match"):
        smoke.validate_responses(responses, case)


def test_success_json_missing_field_is_rejected():
    case = smoke.CASES[2]
    responses = _make_responses(case)
    responses[1]["message"]["json_object"].pop("warnings")

    with pytest.raises(smoke.SmokeError, match="missing warnings"):
        smoke.validate_responses(responses, case)


def test_success_without_blob_is_rejected():
    case = smoke.CASES[2]
    responses = _make_responses(case)
    responses.pop()

    with pytest.raises(smoke.SmokeError, match="expected 3 response messages"):
        smoke.validate_responses(responses, case)


def test_invalid_blob_base64_is_rejected():
    case = smoke.CASES[2]
    responses = _make_responses(case)
    responses[2]["message"]["blob"] = "not base64!"

    with pytest.raises(smoke.SmokeError, match="not valid base64"):
        smoke.validate_responses(responses, case)


def test_non_zip_blob_is_rejected():
    case = smoke.CASES[2]
    responses = _make_responses(case)
    responses[2]["message"]["blob"] = base64.b64encode(b"not a zip").decode("ascii")

    with pytest.raises(smoke.SmokeError, match="not a DOCX zip archive"):
        smoke.validate_responses(responses, case)


def test_wrong_blob_metadata_is_rejected():
    case = smoke.CASES[2]
    responses = _make_responses(case)
    responses[2]["meta"]["filename"] = "other.docx"

    with pytest.raises(smoke.SmokeError, match="blob filename"):
        smoke.validate_responses(responses, case)


def test_text_mismatch_is_rejected():
    case = smoke.CASES[0]
    responses = _make_responses(case)
    responses[1]["message"]["text"] = "wrong text"

    with pytest.raises(smoke.SmokeError, match="does not match the expected text"):
        smoke.validate_responses(responses, case)


def _chunk_blob_response(response: dict[str, Any], chunk_size: int = 4) -> list[dict[str, Any]]:
    data = base64.b64decode(response["message"]["blob"])
    blob_id = "blob-1"
    pieces = [data[offset:offset + chunk_size] for offset in range(0, len(data), chunk_size)]
    chunks: list[dict[str, Any]] = []
    for sequence, piece in enumerate(pieces):
        chunks.append(
            {
                "type": "blob_chunk",
                "message": {
                    "id": blob_id,
                    "sequence": sequence,
                    "total_length": len(data),
                    "blob": base64.b64encode(piece).decode("ascii"),
                    "end": False,
                },
                "meta": response.get("meta"),
            }
        )
    chunks.append(
        {
            "type": "blob_chunk",
            "message": {
                "id": blob_id,
                "sequence": len(pieces),
                "total_length": len(data),
                "blob": "",
                "end": True,
            },
            "meta": response.get("meta"),
        }
    )
    return chunks


def test_chunked_blob_responses_are_accepted():
    case = smoke.CASES[2]
    responses = _make_responses(case)
    responses[2:] = _chunk_blob_response(responses[2])

    result = smoke.validate_responses(responses, case)

    assert result["name"] == case.name


def test_chunked_blob_sequence_gap_is_rejected():
    case = smoke.CASES[2]
    responses = _make_responses(case)
    chunks = _chunk_blob_response(responses[2])
    del chunks[1]
    responses[2:] = chunks

    with pytest.raises(smoke.SmokeError, match="gap or duplicate"):
        smoke.validate_responses(responses, case)


def test_chunked_blob_missing_end_chunk_is_rejected():
    case = smoke.CASES[2]
    responses = _make_responses(case)
    chunks = _chunk_blob_response(responses[2])
    responses[2:] = chunks[:-1]

    with pytest.raises(smoke.SmokeError, match="end flag is inconsistent"):
        smoke.validate_responses(responses, case)


def test_chunked_blob_total_length_mismatch_is_rejected():
    case = smoke.CASES[2]
    responses = _make_responses(case)
    chunks = _chunk_blob_response(responses[2])
    for chunk in chunks:
        chunk["message"]["total_length"] += 1
    responses[2:] = chunks

    with pytest.raises(smoke.SmokeError, match="blob chunks total"):
        smoke.validate_responses(responses, case)


def test_chunked_blob_with_mixed_ids_is_rejected():
    case = smoke.CASES[2]
    responses = _make_responses(case)
    chunks = _chunk_blob_response(responses[2])
    chunks[-1]["message"]["id"] = "other-blob"
    responses[2:] = chunks

    with pytest.raises(smoke.SmokeError, match="different blob ids"):
        smoke.validate_responses(responses, case)


def test_request_payload_uses_the_plugin_identity():
    case = smoke.CASES[0]

    payload = smoke._request_payload("smoke-1", case)

    assert payload == {
        "invoke_id": "smoke-1",
        "type": "tool",
        "action": "invoke_tool",
        "request": {
            "provider": "md2docx",
            "tool": "md_to_docx",
            "credentials": {},
            "tool_parameters": {"markdown_content": "   "},
        },
    }
