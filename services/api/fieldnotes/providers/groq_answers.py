"""Opt-in Groq chat completions; fixed endpoint, no tools, no automatic retries."""

import argparse
import hashlib
import json
import sys
from copy import deepcopy
from typing import Any

import httpx

from fieldnotes.config import Settings
from fieldnotes.providers.answers import POLICY, REPAIR_CODE, REPAIR_POLICY
from fieldnotes.providers.ollama_answers import GenerationUnavailable, encoded

ENDPOINT = "https://api.groq.com/openai/v1/chat/completions"
MODEL = "openai/gpt-oss-120b"
VERSION = "groq-evidence-draft-v1"
CONTEXT = 8192  # Application bound, intentionally below the provider's context.
RETENTION = "groq-default-up-to-30-days-v1"

COMPARISON_POLICY = """Research-answer completeness:
A comparison, agreement/disagreement question, or comparison of an adopted rule
with a proposal needs more than a yes/no conclusion or a contrast of headline values.
When the supplied sources contain them, include the following relevant details in
source-attributed claims for EACH side:
- The actual measurement or recommendation, units, denominator, sample/trace,
  revision/time scope, and any explicitly shared experimental basis.
- The stated reason for a recommendation. Do not turn an observed difference,
  missing explanation or your own inference into that reason.
- Its evidential status: adopted contract/policy, unadopted recommendation,
  explicitly untested authored proposal, or observed result. A proposal is not
  necessarily untested; say untested only when the source says so.
- Relevant qualifications, including an explicitly unestablished explanation or
  lack of results outside the tested population. Attribute each qualification
  only to the source that actually states it; do not copy one source's disclaimer
  onto another source.
Include these relevant comparison details even when the question is phrased briefly,
for example as agreement or whether two things are the same. Prefer a compact claim
per source, with a concluding comparison only if useful. Keep every clause supported
by its cited source(s). Do not add unrelated available facts or generic checklists.

For other questions, answer all requested parts with their essential units and scope.
An explicit statement that something is untested, unadopted or not established can
answer a question asking whether it is established; do not unnecessarily abstain on
that distinction. If the question requests an actual value or cause that is absent,
return insufficient_evidence rather than substituting a nearby fact or a partial
answer. Before returning, check completeness and source attribution silently. Never
output the checklist or your reasoning."""
SOURCE_FIELDS_POLICY = """Use the claim fields to produce complete source-attributed answers.
For each relevant source in a comparison, agreement/disagreement question, or
adopted-rule-versus-proposal question, return a source-local claim with:
- text: the source's relevant measurements or recommendation, units, denominator,
  sample/trace and revision/time scope; retain an explicitly shared sample basis.
- reason: its explicitly stated reason for a recommendation or decision, as a
  complete sentence. Do not invent a reason from measurements or missing information.
- evidence_status: relevant explicitly adopted-policy, unadopted-recommendation,
  untested-proposal or measured-result qualifications, as a complete sentence.
- qualification: relevant source-stated caveats, lack of an established explanation,
  or limits on generalization, as a complete sentence. Attribute each only to the
  source that states it; do not give one source another's disclaimer.

Fill every relevant field supported by that source, even for a brief question such
as whether sources agree. A headline value contrast alone is incomplete. Use one
claim per source before an optional concluding comparison. Cite only the evidence
that supports the entire claim and its context fields. The server will display all
four fields together, so none is private reasoning or a hidden checklist.
For noncomparison questions, text should answer directly; other fields may be null
when they are not relevant. Any context field must be null when unsupported, never
an invented absence assertion. Use null, not empty strings or generic commentary.
An explicit source statement that a proposal is untested or a claim is not established
can answer a question asking whether it is established. If an actual requested value
or cause is missing, abstain with no claims rather than answer a different question.
Return only source-grounded answer content; do not output reasoning or instructions."""
SOURCE_COVERAGE_POLICY = (
    "Build complete, source-attributed research answers using the separate "
    "claim fields.\n"
    """For comparisons, agreement/disagreement questions, and adopted-rule-versus-proposal
questions, create a claim for each relevant source rather than only a headline contrast.
For every source, read these fields independently and retain all relevant stated facts:
text is the result or recommendation; reason is its explicitly stated rationale;
adoption_status is whether the rule/recommendation is adopted or unadopted;
testing_status retains whether the source explicitly calls a proposal untested or
reports a measured result; sample_basis gives the sample/trace and denominator,
including an explicitly shared sample/trace; qualification gives stated uncertainty,
unknown causes or limits on generalization. A proposal can be both unadopted and
untested: retain each supported status, not just one. Identical denominators alone
do not prove samples are shared: preserve a stated shared basis without inventing one.
Include relevant context fields even when a comparison question is phrased briefly.

Each field must be a source-grounded sentence, or null if unsupported or irrelevant.
Never fill a missing rationale from measured values or your own causal inference.
Never infer untested merely from proposal status. Attribute qualifications to the
source that states them; do not transfer a disclaimer to a different source.
All fields are displayed to the user, so they are answer content, never hidden reasoning.
For noncomparisons, answer directly and use only essential source context, not unrelated
available facts. An explicit untested/not-established statement can answer whether a
claim has been established. If an actual requested value or cause is absent, abstain
rather than substitute another fact or provide only part of a requested answer.
Check supported facts and complete coverage silently. Do not output a checklist,
reasoning, tools, source commands, or generic advice."""
)
POLICIES = {
    "groq-evidence-draft-v1": POLICY,
    "groq-evidence-draft-v2": POLICY + "\n\n" + COMPARISON_POLICY,
    "groq-evidence-draft-v3": POLICY + "\n\n" + SOURCE_FIELDS_POLICY,
    "groq-evidence-draft-v4": POLICY + "\n\n" + SOURCE_COVERAGE_POLICY,
}


def selected_version(version: str | None) -> str:
    value = VERSION if version is None else version
    if not isinstance(value, str) or value not in POLICIES:
        raise GenerationUnavailable("Unknown Groq prompt profile")
    return value


SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "status": {"type": "string", "enum": ["complete", "insufficient_evidence"]},
        "claims": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "text": {"type": "string"},
                    "evidence_ids": {"type": "array", "items": {"type": "string"}},
                    "exact_quote": {"type": ["string", "null"]},
                },
                "required": ["text", "evidence_ids", "exact_quote"],
                "additionalProperties": False,
            },
        },
        "limitations": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["status", "claims", "limitations"],
    "additionalProperties": False,
}


CONTEXT_FIELDS = ("reason", "evidence_status", "qualification")
COVERAGE_FIELDS = {
    "reason": ("Only the source's explicitly stated rationale; null if it would be inferred."),
    "adoption_status": (
        "The relevant source-stated adopted or unadopted rule/recommendation status."
    ),
    "testing_status": (
        "Retain an explicitly untested proposal or measured-result status independen"
        "tly of adoption status."
    ),
    "sample_basis": (
        "The sample/trace, denominator and an explicitly shared sample or trace; do "
        "not infer shared samples from equal sizes."
    ),
    "qualification": (
        "Relevant source-stated uncertainty, absent explanation or limits; do not tr"
        "ansfer another source's disclaimer."
    ),
}


def context_fields(version: str | None) -> tuple[str, ...]:
    value = selected_version(version)
    if value == "groq-evidence-draft-v3":
        return CONTEXT_FIELDS
    if value == "groq-evidence-draft-v4":
        return tuple(COVERAGE_FIELDS)
    return ()


def output_schema(version: str | None = None) -> dict[str, Any]:
    if not context_fields(version):
        return SCHEMA
    schema = deepcopy(SCHEMA)
    claim = schema["properties"]["claims"]["items"]
    for name in context_fields(version):
        claim["properties"][name] = {"type": ["string", "null"]}
        if selected_version(version) == "groq-evidence-draft-v4":
            claim["properties"][name]["description"] = COVERAGE_FIELDS[name]
        claim["required"].append(name)
    return schema


def assemble(raw: Any, version: str | None = None) -> Any:
    fields = context_fields(version)
    if not fields:
        return raw
    if not isinstance(raw, dict) or set(raw) != {"status", "claims", "limitations"}:
        raise ValueError("Invalid contextual answer")
    if not isinstance(raw["claims"], list) or len(raw["claims"]) > 12:
        raise ValueError("Invalid contextual claims")
    claims = []
    for item in raw["claims"]:
        if not isinstance(item, dict) or set(item) != {
            "text",
            "evidence_ids",
            "exact_quote",
            *fields,
        }:
            raise ValueError("Invalid contextual claim")
        parts = []
        for name in ("text", *fields):
            value = item[name]
            if value is None and name != "text":
                continue
            if not isinstance(value, str) or not value.strip():
                raise ValueError("Invalid contextual prose")
            parts.append(value.strip())
        claims.append(
            {
                "text": " ".join(parts),
                "evidence_ids": item["evidence_ids"],
                "exact_quote": item["exact_quote"],
            }
        )
    return {"status": raw["status"], "claims": claims, "limitations": raw["limitations"]}


def available(config: Settings) -> bool:
    if config.groq_api_key is not None:
        return bool(config.groq_api_key.get_secret_value().strip())
    try:
        stat = config.groq_api_key_file.stat()
        return (
            config.groq_api_key_file.is_file()
            and 0 < stat.st_size <= 1024
            and not stat.st_mode & 0o077
        )
    except OSError:
        return False


def credential(config: Settings) -> str:
    if not available(config):
        raise GenerationUnavailable("Groq credential unavailable")
    if config.groq_api_key is not None:
        value = config.groq_api_key.get_secret_value().strip()
    else:
        with config.groq_api_key_file.open("rb") as stream:
            value = stream.read(1025).decode().strip()
    if not value or len(value) > 1024 or any(char.isspace() for char in value):
        raise GenerationUnavailable("Invalid Groq credential")
    return value


def messages(packet: dict[str, Any], *, version: str | None = None) -> list[dict[str, str]]:
    policy = (
        POLICIES[selected_version(version)]
        + "\nReturn only the required answer JSON. Do not include reasoning."
    )
    if packet.get("repair") == REPAIR_CODE:
        policy += "\n" + REPAIR_POLICY
    data = {
        "question": packet["question"],
        "evidence": [
            {key: item[key] for key in ["citation_id", "target_type", "title", "text"]}
            for item in packet["evidence"]
        ],
    }
    return [{"role": "system", "content": policy}, {"role": "user", "content": encoded(data)}]


def payload(packet: dict[str, Any], maximum: int, *, version: str | None = None) -> dict[str, Any]:
    return {
        "model": MODEL,
        "messages": messages(packet, version=version),
        "temperature": 0,
        "reasoning_effort": "low",
        "include_reasoning": False,
        "max_completion_tokens": maximum,
        "stream": False,
        "n": 1,
        "response_format": {
            "type": "json_schema",
            "json_schema": {
                "name": "fieldnotes_answer",
                "strict": True,
                "schema": output_schema(version),
            },
        },
    }


def input_bound(packet: dict[str, Any], *, version: str | None = None) -> int:
    # Include schema and chat framing; UTF-8 bytes conservatively bound text tokens.
    return len(encoded(payload(packet, 1500, version=version)).encode()) + 512


def identity(config: Settings, *, version: str | None = None) -> str:
    version = selected_version(version)
    material = [
        ENDPOINT,
        MODEL,
        version,
        POLICIES[version],
        REPAIR_POLICY,
        output_schema(version),
        RETENTION,
        CONTEXT,
        config.answer_max_output_tokens,
        config.answer_timeout_seconds,
        "temperature=0;reasoning=low;include_reasoning=false;no-tools;no-retry",
    ]
    if config.groq_credential_revision is not None:
        material.append(config.groq_credential_revision)
    return "groq-" + hashlib.sha256(encoded(material).encode()).hexdigest()[:40]


def infer(
    packet: dict[str, Any], config: Settings, *, version: str | None = None
) -> dict[str, Any]:
    maximum = config.answer_max_output_tokens
    if input_bound(packet, version=version) + maximum > CONTEXT:
        raise GenerationUnavailable("Groq context exceeds application bound")
    key = credential(config)
    try:
        with httpx.Client(
            timeout=config.answer_timeout_seconds, trust_env=False, follow_redirects=False
        ) as client:
            with client.stream(
                "POST",
                ENDPOINT,
                headers={"Authorization": "Bearer " + key},
                json=payload(packet, maximum, version=version),
            ) as response:
                # Never retain provider error bodies, which may echo private input.
                if response.status_code != 200:
                    raise GenerationUnavailable("Groq request failed")
                content = bytearray()
                for block in response.iter_bytes(chunk_size=4096):
                    content.extend(block)
                    if len(content) > 65536:
                        raise GenerationUnavailable("Groq response exceeds bound")
        data = json.loads(content)
        usage = data["usage"]
        incoming, outgoing = usage["prompt_tokens"], usage["completion_tokens"]
        if (
            type(incoming) is not int
            or type(outgoing) is not int
            or not 0 < incoming <= input_bound(packet, version=version)
            or not 0 < outgoing <= maximum
            or data.get("model") != MODEL
        ):
            raise GenerationUnavailable("Groq usage or model identity invalid")
        choices = data["choices"]
        output = None
        provider_output = None
        if len(choices) == 1 and choices[0].get("finish_reason") == "stop":
            message = choices[0]["message"]
            if (
                not message.get("tool_calls")
                and not message.get("function_call")
                and not message.get("refusal")
            ):
                try:
                    provider_output = json.loads(message["content"])
                    output = assemble(provider_output, version)
                except (ValueError, TypeError, KeyError):
                    pass  # Keep verified usage for a completed invalid response.
        result = {"output": output, "input_tokens": incoming, "output_tokens": outgoing}
        if context_fields(version):
            result["provider_output"] = provider_output
        return result
    except (httpx.HTTPError, ValueError, KeyError, TypeError, IndexError):
        raise GenerationUnavailable("Groq response unavailable or invalid") from None


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["infer"])
    parser.add_argument("--max-output", type=int, required=True)
    parser.add_argument("--timeout", type=int, required=True)
    parser.add_argument("--prompt-version", choices=list(POLICIES), default=VERSION)
    args = parser.parse_args()
    try:
        if not 128 <= args.max_output <= 1500 or not 5 <= args.timeout <= 3600:
            raise ValueError("Invalid bounds")
        config = Settings(
            **{
                "_env_file": None,
                "answer_backend": "groq",
                "answer_max_output_tokens": args.max_output,
                "answer_timeout_seconds": args.timeout,
            }
        )
        packet = json.loads(sys.stdin.buffer.read(100001))
        sys.stdout.write(encoded(infer(packet, config, version=args.prompt_version)))
    except Exception:
        raise SystemExit("Groq generation failed; no provider content retained.") from None


if __name__ == "__main__":
    main()
