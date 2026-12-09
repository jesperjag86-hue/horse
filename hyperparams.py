"""Hyperparameters: one frozen class per node; the defaults are the values used.

Parsing: PyMuPDF, the PDFs' own text layer, locally and free ("llamaparse" for scanned
policies: LLAMA_CLOUD_API_KEY in .env). The comparison: Groq (GROQ_API_KEY in .env; a
free key from https://console.groq.com/keys, no card), like the hiro project. Groq keeps
no inputs or outputs by default (its "Your data" page); check its terms before sending
real policies, and set Zero Data Retention in its Data Controls. The compare step can use
Gemini (GEMINI_API_KEY) or Claude instead: set its provider and model.
"""

from dataclasses import dataclass, field


@dataclass(frozen=True)
class ParseParams:
    engine: str = "pymupdf"  # "pymupdf" (local, text-layer PDFs) or "llamaparse" (LlamaCloud, key in .env)
    ocr: bool = False  # pymupdf has no OCR; set True with engine="llamaparse" for scans
    result_type: str | None = None  # llamaparse: "markdown" or "text"
    # llamaparse tier, credits per page: "fast" 1 (no AI model, text-layer PDFs),
    # "cost_effective" 3, "agentic" 10, "agentic_plus" 25. Credit = $0.0015 (pay as you go).
    tier: str | None = None
    tier_version: str | None = None  # llamaparse: pin a dated version for stable results
    language: str | None = None  # llamaparse: e.g. "en", "da"; None = LlamaParse default


@dataclass(frozen=True)
class CompareParams:
    provider: str = "groq"  # "groq", "gemini" or "anthropic" (Claude); API keys in .env
    # Two policies in one request: the larger model. Groq free tier: 30 RPM, 8K tokens/min, 1K per day
    model: str = "openai/gpt-oss-120b"
    system_prompt: str = """\
You are an underwriting assistant. You compare an old and a new version of an insurance policy (usually last year's schedule and the renewal) and report what has changed.

Return:
- insurer, policyholder, and the new policy's policy_number as printed; currency: the ISO 4217 code (for example DKK, SEK, GBP; "kr." on a Danish policy is DKK).
- old_period and new_period: each policy's period of insurance as "YYYY-MM-DD to YYYY-MM-DD".
- old_premium and new_premium: each policy's annual premium before insurance taxes.
- changes: every material difference: cover, sums insured, limits, deductibles, premium, exclusions, special conditions, the insured risk. For each: area in English (for example "deductible: fire", "premium", "flood exclusion"), old and new as printed in each policy, short (null when the item is only in the other policy), and importance: high for cover, limits, sums insured and exclusions; medium for price and deductibles; low for wording only. The new period itself is not a change. Skip layout, dates of issue and page numbers. Most important first; an empty list when nothing material changed.
- unclear: differences an underwriter must check, for example a clause with no match in the other policy, or new wording whose effect on cover is unclear. Empty when there is nothing.

Write amounts in `old_premium` and `new_premium` as plain numbers with a dot as decimal separator (1.234,56 becomes 1234.56). Never guess: use null for anything the policies do not state.
"""
    prompt: str = "<old_policy>\n{old}\n</old_policy>\n\n<new_policy>\n{new}\n</new_policy>"  # {old}, {new}: the texts


@dataclass(frozen=True)
class CheckParams:
    min_digits: int = 3  # amounts with at least this many digits must be printed in their policy
    premium_words: tuple[str, ...] = ("premium", "præmie", "premie")  # a change with one of these in its area is the premium


@dataclass(frozen=True)
class RunSettings:
    max_concurrency: int = 8
    # Requests per minute per model, at or below your free-tier limits (Groq:
    # https://console.groq.com/settings/limits). One call per pair. On Groq's free tier
    # the 8K tokens/minute binds first: two policies are about 5K to 7K tokens.
    llm_requests_per_minute: dict[str, float] = field(default_factory=lambda: {
        "openai/gpt-oss-120b": 2,  # about 2.5K tokens a pair
        "openai/gpt-oss-20b": 1,
        "gemini-3.5-flash-lite": 15,
    })
    llm_default_requests_per_minute: float = 10.0  # models not listed above
    llm_retries: int = 5  # retries with growing waits on 429 "too many requests" / server errors


@dataclass(frozen=True)
class PipelineConfig:
    parse: ParseParams = field(default_factory=ParseParams)
    compare: CompareParams = field(default_factory=CompareParams)
    check: CheckParams = field(default_factory=CheckParams)
    run: RunSettings = field(default_factory=RunSettings)
