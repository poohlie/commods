import anthropic
import config


def _format_table(df, label: str) -> str:
    rows = [f"{'Level':<12} {'Name':<22} {'Component':<22} {'Return%':>9} {'Contrib%':>10} {'Wt%':>7}"]
    rows.append("-" * 88)
    for _, r in df.iterrows():
        rows.append(
            f"{r['level']:<12} {r['gs_cons_code']:<22} {r['gs_comp_code']:<22}"
            f" {r['period_return']*100:>8.3f}% {r['period_contribution']*100:>9.4f}% {r['avg_weight']*100:>6.2f}%"
        )
    return "\n".join(rows)


def generate_facts_list(
    qtd_df, fytd_df,
    qtd_index_return: float, fytd_index_return: float,
    qtd_start, qtd_end, fytd_start, fytd_end, fytd_label: str
) -> str:
    prompt_template = (config.PROMPTS_DIR / "summarization.txt").read_text()

    prompt = prompt_template.format(
        period_label=f"QTD {qtd_start} – {qtd_end}",
        qtd_start=qtd_start, qtd_end=qtd_end,
        fytd_label=fytd_label, fytd_start=fytd_start, fytd_end=fytd_end,
        qtd_index_return=f"{qtd_index_return*100:.3f}",
        fytd_index_return=f"{fytd_index_return*100:.3f}",
        qtd_table=_format_table(qtd_df, "QTD"),
        fytd_table=_format_table(fytd_df, "FYTD"),
    )

    client = anthropic.Anthropic(api_key=config.ANTHROPIC_API_KEY)
    response = client.messages.create(
        model=config.LLM_MODEL,
        max_tokens=1500,
        system=[
            {
                "type": "text",
                "text": "You are a professional commodity analyst producing internal performance summaries.",
                "cache_control": {"type": "ephemeral"},
            }
        ],
        messages=[{"role": "user", "content": prompt}],
    )
    return response.content[0].text
