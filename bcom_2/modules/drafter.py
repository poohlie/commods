import anthropic
import config
from modules.logger import get_approved_in_fy


# ── Template helpers ──────────────────────────────────────────────────────────

def _render(template: str, **kwargs) -> str:
    """Safe placeholder substitution that won't choke on { } in LLM-generated content."""
    for key, value in kwargs.items():
        template = template.replace("{" + key + "}", str(value))
    return template


def _load_sample() -> str:
    path = config.SAMPLE_COMMENTARY_PATH
    return path.read_text().strip() if path.exists() else ""


def _style_block(commentary_type: str) -> str:
    sample = _load_sample()
    lines = []
    if sample:
        lines.append("=== STYLE REFERENCE — tone and structure only; do not copy its content ===")
        lines.append(sample)
        lines.append("=== END STYLE REFERENCE ===")

    records = get_approved_in_fy(fy_label=None)
    key = "qtd_commentary" if commentary_type == "qtd" else "fytd_commentary"
    examples = [r for r in records if r.get(key) and len(r[key].strip()) > 80][-2:]
    if examples:
        lines.append("\nAdditional approved examples (same style required):")
        for r in examples:
            lines.append(f"\n[{r.get('fy_label','')} {r.get('quarter','')}]\n{r[key]}")
    return "\n".join(lines)


def _prior_quarter_context(fy_label: str, current_qtd_end) -> str:
    records = get_approved_in_fy(fy_label=fy_label)
    prior = [
        r for r in records
        if r.get("period_qtd_end")
        and r["period_qtd_end"] < str(current_qtd_end)
        and len(r.get("qtd_commentary", "").strip()) > 80
    ]
    if not prior:
        return ""
    lines = ["Prior quarter QTD commentaries (same financial year):"]
    for r in prior:
        lines.append(f"\n[{r.get('quarter','')} commentary]\n{r.get('qtd_commentary','')}")
    return "\n".join(lines)


# ── LLM call ─────────────────────────────────────────────────────────────────

def _call_llm(prompt: str, max_tokens: int = 600) -> str:
    client = anthropic.Anthropic(api_key=config.ANTHROPIC_API_KEY)
    response = client.messages.create(
        model=config.LLM_MODEL,
        max_tokens=max_tokens,
        system=[{
            "type": "text",
            "text": (
                "You are a professional commodity analyst drafting quarterly investment commentary. "
                "Write in clear, concise, formal English — no jargon. "
                "Base every sentence strictly on the quantitative performance facts provided. "
                "Do not introduce any macro news, geopolitical events, weather, or external context "
                "that is not explicitly stated in the performance facts. "
                "News enrichment is handled in a separate step."
            ),
            "cache_control": {"type": "ephemeral"},
        }],
        messages=[{"role": "user", "content": prompt}],
    )
    return response.content[0].text.strip()


# ── Public API ────────────────────────────────────────────────────────────────

def draft_both(
    facts_list: str,
    period_label: str, qtd_start, qtd_end,
    fytd_label: str, fytd_start, fytd_end,
    fy_label: str, current_qtd_end,
    is_q1: bool,
) -> tuple[str, str]:
    """Draft QTD and FYTD in a single LLM call to minimise API usage."""
    qtd_template  = (config.PROMPTS_DIR / "drafting_qtd.txt").read_text()
    fytd_template = (config.PROMPTS_DIR / "drafting_fytd.txt").read_text()

    if is_q1:
        prior_section = (
            "Note: this is Q1 of the financial year — FYTD and QTD cover the same period. "
            "The FYTD commentary must reflect this and must not reference prior quarters."
        )
    else:
        prior_ctx = _prior_quarter_context(fy_label, current_qtd_end)
        prior_section = prior_ctx or "(No prior quarter commentaries found for this financial year.)"

    qtd_prompt = _render(
        qtd_template,
        period_label=period_label,
        qtd_start=str(qtd_start), qtd_end=str(qtd_end),
        facts_list=facts_list,
    )

    # Draft QTD first (needed as input to FYTD prompt)
    qtd_draft = _call_llm(qtd_prompt)

    fytd_prompt = _render(
        fytd_template,
        fytd_label=fytd_label,
        fytd_start=str(fytd_start), fytd_end=str(fytd_end),
        fytd_facts=facts_list,
        period_label=period_label,
        qtd_draft=qtd_draft,
        prior_quarters_section=prior_section,
    )

    fytd_draft = _call_llm(fytd_prompt)
    return qtd_draft, fytd_draft
