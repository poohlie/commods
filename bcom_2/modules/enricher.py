import anthropic
import config


def _render(template: str, **kwargs) -> str:
    for key, value in kwargs.items():
        template = template.replace("{" + key + "}", str(value))
    return template


def _load_sample() -> str:
    path = config.SAMPLE_COMMENTARY_PATH
    return path.read_text().strip() if path.exists() else ""


def _enrich_one(draft: str, label: str, qtd_start, qtd_end) -> str:
    """Enrich a single commentary paragraph with web-search context."""
    prompt = _render(
        (config.PROMPTS_DIR / "enrichment.txt").read_text(),
        label=label,
        draft=draft,
        qtd_start=str(qtd_start),
        qtd_end=str(qtd_end),
        style_block=_load_sample(),
    )

    client = anthropic.Anthropic(api_key=config.ANTHROPIC_API_KEY)
    response = client.messages.create(
        model=config.LLM_MODEL,
        max_tokens=600,
        system=[{
            "type": "text",
            "text": (
                "You are enriching a single commodity commentary paragraph with verified macro "
                "context from web search. Keep the output to one concise paragraph (~three sentences). "
                "Do not add headers, labels, or markdown."
            ),
            "cache_control": {"type": "ephemeral"},
        }],
        tools=[{
            "type": "web_search_20250305",
            "name": "web_search",
            "max_uses": 1,
        }],
        messages=[{"role": "user", "content": prompt}],
    )

    # Concatenate ALL text blocks — the model may split its output across
    # multiple blocks when it interrupts itself to run a web search mid-sentence.
    # Taking only [-1] gives a fragment; joining restores the full paragraph.
    text_blocks = [b.text for b in response.content if hasattr(b, "text") and b.text.strip()]
    result = "".join(text_blocks).strip()
    return result if result else draft   # fall back to original if empty


def enrich_commentary(qtd_draft: str, fytd_draft: str, qtd_start, qtd_end) -> tuple[str, str]:
    """Enrich QTD and FYTD separately to avoid split-parsing fragility."""
    qtd_enriched  = _enrich_one(qtd_draft,  "QTD",  qtd_start, qtd_end)
    fytd_enriched = _enrich_one(fytd_draft, "FYTD", qtd_start, qtd_end)
    return qtd_enriched, fytd_enriched
