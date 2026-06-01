# Commodities Commentary Tool — Build Specification

## Overview

A Streamlit application that automates the generation of QTD and FYTD commodities commentary for the BCOM index. The workflow combines deterministic data processing (Layer 1) with LLM-driven analysis and drafting (Layer 2), with human-in-the-loop checkpoints for validation, editing, and approval. Both preparer and reviewer access the same hosted Streamlit instance over the local network.

---

## Technology Stack

- **Frontend/App framework**: Streamlit
- **Language**: Python 3.10+
- **LLM**: Anthropic Claude API (`claude-sonnet-4-20250514`)
- **Web search**: Anthropic API web search tool
- **Data**: CSV flat files (daily constituent returns, weights, index-level performance)
- **Commentary log**: JSON or CSV flat file, stored in the project directory
- **Hosting**: Local Streamlit server, accessible over LAN (`--server.address 0.0.0.0 --server.port 8501`)

---

## Project Structure

```
commodities-commentary/
├── app.py                     # Main Streamlit app entry point
├── config.py                  # Config: file paths, LLM model, column name mappings
├── data/
│   └── bcom_daily.csv         # Single flat file: all returns, weights, contributions
├── commentary_log/
│   └── commentary_log.json    # Persistent log of approved commentaries
├── prompts/
│   ├── summarization.txt      # Step 2 LLM prompt template
│   ├── drafting_qtd.txt       # Step 3 QTD draft prompt template
│   ├── drafting_fytd.txt      # Step 3 FYTD draft prompt template
│   └── enrichment.txt         # Step 4 macro enrichment prompt template
├── modules/
│   ├── data_loader.py         # Step 1: CSV loading and period aggregation
│   ├── summarizer.py          # Step 2: LLM performance summarization
│   ├── drafter.py             # Step 3: LLM commentary drafting
│   ├── enricher.py            # Step 4: LLM web search enrichment
│   └── logger.py              # Step 6: commentary logging and archival
└── requirements.txt
```

---

## Data Assumptions

### Index hierarchy

The BCOM index is structured across three levels:

```
Index (BCOMTRCUST)
└── Component  (e.g. Precious Metals — BCOMPRTR)
    └── Constituent  (e.g. Gold — BCOMGCTR, Silver — BCOMNATR)
        └── Contract  (individual futures, identified by GS_SEC_ID)
```

- A **component** groups related constituents (e.g. Precious Metals, Energy, Agriculture)
- A **constituent** is a single commodity (e.g. Gold, Silver, Natural Gas)
- Each constituent may hold one or more **futures contracts** on any given day, distinguished by `GS_SEC_ID` and `GS_MATURITY_DT`

---

### Single CSV flat file

All data lives in one CSV file. Columns (all uppercase as delivered):

| Column | Type | Description |
|---|---|---|
| `INDEX` | str | Index or sub-index ticker. `BCOMTRCUST` = top-level index. Component and constituent rows carry their own sub-index ticker (e.g. `BCOMPRTR`, `BCOMGCTR`). |
| `DATE` | str | Date of the metric. Format: `DD/MM/YYYY`. Parse with `pd.to_datetime(df['DATE'], dayfirst=True)`. |
| `DATA_TYPE` | str | One of: `RETURN`, `WEIGHT`, `CONTRIBUTION` |
| `GS_CONS_CODE` | str | Constituent name (e.g. `GOLD`, `SILVER`). `Not Applicable` at index level. Equals `GS_COMP_CODE` when the row is a component-level row. |
| `GS_COMP_CODE` | str | Component name (e.g. `PRECIOUS METALS`). `Not Applicable` at index level. |
| `TIMESPAN` | str | Currently always `1D` (daily). |
| `AGG_VALUE` | float | The metric value for that row (return, weight, or contribution). |
| `GS_MATURITY_DT` | str | Maturity date of the futures contract. Populated only for contract-level rows. Format: `DD/MM/YYYY`. NaN otherwise. |
| `GS_SEC_ID` | float | Futures contract security identifier. Populated only for contract-level rows. NaN otherwise. |

**Row identification logic:**
- **Index-level row**: `GS_CONS_CODE == 'Not Applicable'` and `GS_COMP_CODE == 'Not Applicable'`
- **Component-level row**: `GS_CONS_CODE == GS_COMP_CODE` (and neither is `Not Applicable`)
- **Constituent-level row**: `GS_CONS_CODE != GS_COMP_CODE` and `GS_SEC_ID` is NaN
- **Contract-level row**: `GS_CONS_CODE != GS_COMP_CODE` and `GS_SEC_ID` is not NaN

---

### Computation methods

All computations filter the single flat file for the required date range first.

#### Contribution — contract level
```python
# Filter: specific GS_SEC_ID, DATA_TYPE == 'CONTRIBUTION'
contrib = df[(df['GS_SEC_ID'] == sec_id) & (df['DATA_TYPE'] == 'CONTRIBUTION')]
# Chainlink: (1 + r1) * (1 + r2) * ... - 1
period_contribution = (1 + contrib['AGG_VALUE']).prod() - 1
```

#### Contribution — constituent level
```python
# Filter: GS_CONS_CODE == constituent, GS_CONS_CODE != GS_COMP_CODE, DATA_TYPE == 'CONTRIBUTION'
# Multiple contracts may exist per day — sum them first
daily = (df[(df['GS_CONS_CODE'] == constituent) &
            (df['GS_CONS_CODE'] != df['GS_COMP_CODE']) &
            (df['DATA_TYPE'] == 'CONTRIBUTION')]
         .groupby(['DATE', 'GS_CONS_CODE'])['AGG_VALUE'].sum()
         .reset_index())
# Chainlink daily totals
period_contribution = (1 + daily['AGG_VALUE']).prod() - 1
```

#### Contribution — component level
```python
# Filter: GS_COMP_CODE == component, DATA_TYPE == 'CONTRIBUTION'
contrib = df[(df['GS_COMP_CODE'] == component) & (df['DATA_TYPE'] == 'CONTRIBUTION')]
period_contribution = (1 + contrib['AGG_VALUE']).prod() - 1
```

#### Own-based return — contract or component level
Same as contribution above but filter `DATA_TYPE == 'RETURN'`.

#### Own-based return — constituent level
Constituent return cannot be read directly; it must be derived:
```python
# Step 1: daily contribution sum per constituent (as above)
# Step 2: daily weight sum per constituent
daily_weight = (df[(df['GS_CONS_CODE'] == constituent) &
                   (df['GS_CONS_CODE'] != df['GS_COMP_CODE']) &
                   (df['DATA_TYPE'] == 'WEIGHT')]
                .groupby(['DATE', 'GS_CONS_CODE'])['AGG_VALUE'].sum()
                .reset_index())
# Step 3: daily own-based return = daily contribution / daily weight
daily_return = daily_contrib['AGG_VALUE'] / daily_weight['AGG_VALUE']
# Step 4: chainlink
period_return = (1 + daily_return).prod() - 1
```

#### Weight — constituent or component
```python
# Sum across contracts per day, then average over the period
daily_weight = (df[(df['GS_CONS_CODE'] == constituent) & (df['DATA_TYPE'] == 'WEIGHT')]
                .groupby('DATE')['AGG_VALUE'].sum())
avg_weight = daily_weight.mean()
```

#### Index-level return
```python
# Filter: INDEX == 'BCOMTRCUST', DATA_TYPE == 'RETURN'
index_ret = df[(df['INDEX'] == 'BCOMTRCUST') & (df['DATA_TYPE'] == 'RETURN')]
period_return = (1 + index_ret['AGG_VALUE']).prod() - 1
```

---

### Project structure update

Since all data is in one flat file, replace the three-file structure with:

```
data/
└── bcom_daily.csv     # Single flat file with all returns, weights, contributions
```

Update `config.py` to reference this single path.

---

### Period definitions

The preparer selects a **reporting month-end date** in the app UI. All period start and end dates are derived automatically from this selection — no manual date entry beyond this single input.

**Financial year convention:**
- FY starts on **1 April** each year
- FY is named after the calendar year in which the majority of months fall — e.g. a month-end of 31 Jan 2026 sits in **FY25/26** (1 Apr 2025 – 31 Mar 2026)
- FY year derivation: if selected month-end is on or after 1 Apr, FY start year = that calendar year; if before 1 Apr, FY start year = previous calendar year

**Quarter boundaries (within the Apr–Mar FY):**
- Q1: 1 Apr – 30 Jun
- Q2: 1 Jul – 30 Sep
- Q3: 1 Oct – 31 Dec
- Q4: 1 Jan – 31 Mar

**Derived dates (all computed in Python from the selected month-end):**

| Variable | Derivation |
|---|---|
| `qtd_end` | Selected month-end date |
| `qtd_start` | First day of the quarter the selected date falls in |
| `fytd_end` | Selected month-end date |
| `fytd_start` | 1 Apr of the FY the selected date sits in |
| `web_search_start` | Same as `qtd_start` |
| `web_search_end` | Same as `qtd_end` |

**Q1 special case:** When the selected month-end falls in Q1 (Apr–Jun), `fytd_start == qtd_start`, so FYTD and QTD cover the same period. The FYTD commentary in this case is the same as QTD — no prior quarters to summarize.

**Prior quarters for FYTD drafting:**
- Retrieve all approved commentaries from `commentary_log.json` where `period_qtd_end` falls within the same FY and is earlier than the current `qtd_end`
- Pass these as prior quarter context into the FYTD drafting prompt
- If none exist (Q1), omit the prior quarters section from the prompt entirely

**Implementation note:** Use Python's `dateutil` or `relativedelta` for all date arithmetic. Do not hardcode quarter boundaries as static strings — derive them programmatically from the selected month-end date.

Dates in the CSV are `DD/MM/YYYY` — always parse with `pd.to_datetime(df['DATE'], dayfirst=True)`.

---

## Step-by-Step Build

---

### Step 0 — Reporting Date Selection
**Layer 1 / Deterministic**
**UI (app.py, runs before all other steps)**

**UI elements:**
- `st.date_input("Select reporting month-end date")` — preparer picks the month-end date (e.g. 31 Mar 2026)
- App immediately displays derived dates for confirmation before proceeding:
  - QTD: `{qtd_start}` to `{qtd_end}`
  - FYTD: `{fytd_start}` to `{fytd_end}` (FY{yy}/{yy+1})
  - Web search range: `{qtd_start}` to `{qtd_end}`
- `st.button("Confirm dates and load data")` — gates Step 1

**Output:** `qtd_start`, `qtd_end`, `fytd_start`, `fytd_end` stored in `st.session_state`.

---

### Step 1 — Data Loading & Period Aggregation
**Layer 1 / Deterministic**
**Module**: `modules/data_loader.py`

**Tasks:**
1. Load `data/bcom_daily.csv` into a pandas DataFrame; parse `DATE` with `dayfirst=True`
2. Filter to QTD date range (`qtd_start` to `qtd_end` from session state); repeat for FYTD
3. Derive the full list of components and constituents dynamically from the distinct values of `GS_COMP_CODE` and `GS_CONS_CODE` in the filtered data — do not hardcode
4. For each period, compute the following using the methods in the Data Assumptions section above:
   - **Constituent level**: period contribution (chainlinked), own-based return (derived via contribution ÷ weight), average weight
   - **Component level**: period contribution (chainlinked), own-based return (chainlinked), average weight
   - **Index level**: period return (chainlinked from `BCOMTRCUST` rows)
5. Assemble two output DataFrames (`qtd_df`, `fytd_df`), each with rows at constituent and component level:

| Column | Description |
|---|---|
| `level` | `constituent` or `component` |
| `gs_cons_code` | Constituent name (or same as component if component row) |
| `gs_comp_code` | Component name |
| `period_return` | Own-based return for the period |
| `period_contribution` | Contribution to index return for the period |
| `avg_weight` | Average weight over the period |

5. Also compute a single index-level return row for each period.

**Output**: `qtd_df`, `fytd_df`, `qtd_index_return`, `fytd_index_return` stored in `st.session_state`.

**UI:** `st.button("Run Step 1: Load data")` triggers this step. Show a spinner while computing. Display a success summary (date range, number of components and constituents found) on completion.

---

### Step 2 — Performance Summarization

---

### Step 2 — Performance Summarization
**Layer 2 / LLM**
**Module**: `modules/summarizer.py`

**Tasks:**
1. Format `qtd_df` and `fytd_df` into a structured text table (or JSON) for LLM input
2. Build prompt from `prompts/summarization.txt`, injecting the tables
3. Call Claude API — ask LLM to:
   - Identify notable movers and contributors at both constituent and commodity-type level
   - Produce a narrative-ready ranked facts list for QTD and FYTD separately
   - Flag the largest absolute contributors and detractors (by judgment, no threshold)
4. Parse and display LLM output as a structured facts list

**Output**: Facts list string stored in `st.session_state["facts_list"]`

**UI:** `st.button("Run Step 2: Generate facts list")` triggers this step. Show a spinner during the LLM call.

#### ✋ Checkpoint A — Validation Dashboard (Streamlit UI)

**UI elements:**
- Two-column layout:
  - **Left**: LLM facts list (rendered as formatted text)
  - **Right**: Underlying performance tables (`qtd_df`, `fytd_df`) rendered with `st.dataframe`, sortable by contribution
- `st.button("Confirm and proceed to drafting")` — gated: disabled until preparer clicks confirm
- Optional: `st.text_area` for preparer notes/corrections to feed back into Step 3 prompt

---

### Step 3 — Commentary Drafting
**Layer 2 / LLM**
**Module**: `modules/drafter.py`

**Tasks:**

**QTD draft:**
1. Dynamically retrieve 1–2 past QTD commentaries from `commentary_log.json` as style examples
2. Build prompt from `prompts/drafting_qtd.txt`, injecting:
   - Facts list from Step 2
   - Past commentary examples (style/tone reference)
3. Call Claude API to draft QTD commentary prose

**FYTD draft:**
1. Retrieve current QTD draft (from above)
2. Retrieve prior quarters' approved QTD commentaries from `commentary_log.json` where `period_qtd_end` falls within the same FY and is earlier than the current `qtd_end`
3. If no prior quarters exist (i.e. current period is Q1), omit the prior quarters section from the prompt entirely
4. Build prompt from `prompts/drafting_fytd.txt`, injecting:
   - Facts list (FYTD)
   - Current QTD commentary
   - Prior quarter QTD commentaries (if any), labelled by quarter
   - Past FYTD commentary examples from log
5. Call Claude API to draft FYTD commentary prose

**Output**: Two draft strings stored in `st.session_state["qtd_draft"]` and `st.session_state["fytd_draft"]`

**UI:** `st.button("Run Step 3: Draft commentary")` triggers this step. Show a spinner during LLM calls.

#### ✋ Checkpoint B — Edit Draft (Streamlit UI)

**UI elements:**
- Tab layout: `QTD Commentary` | `FYTD Commentary`
- Each tab: `st.text_area` pre-populated with LLM draft, fully editable by preparer
- `st.button("Confirm edits and proceed to enrichment")` — saves edited text back to session state

---

### Step 4 — Macro & News Enrichment
**Layer 2 / LLM + Web Search**
**Module**: `modules/enricher.py`

**Tasks:**
1. Build prompt from `prompts/enrichment.txt`, injecting:
   - Edited QTD and FYTD drafts from Step 3
   - `qtd_start` and `qtd_end` from session state as the explicit web search date range
   - Instruction to search for commodity-relevant news within that date range
2. Call Claude API with web search tool enabled
3. LLM performs web searches, retrieves relevant macro/news context, and weaves into the existing commentary narrative
4. Return enriched QTD and FYTD commentary drafts

**Output**: Enriched drafts stored in `st.session_state["qtd_enriched"]` and `st.session_state["fytd_enriched"]`

**UI:** `st.button("Run Step 4: Enrich with news")` triggers this step. Show a spinner during the LLM + web search call.

#### ✋ Checkpoint C — Final Edit & Submit (Streamlit UI)

**UI elements:**
- Tab layout: `QTD Commentary` | `FYTD Commentary`
- Each tab: `st.text_area` pre-populated with enriched draft, fully editable
- `st.button("Submit for review")`:
  - Saves final edited text to session state
  - Writes a pending record to `commentary_log.json` with `status: "pending_review"`
  - Displays confirmation: "Submitted. Awaiting reviewer approval."

---

### Step 5 — Reviewer Approval
**Human-in-the-loop / Streamlit UI**

**UI elements (Reviewer role view):**
- Display the pending commentary (status `"pending_review"`) with the period and FY label clearly shown
- Tab layout: `QTD Commentary` | `FYTD Commentary`
- Each tab shows a **side-by-side diff view**:
  - Left panel: preparer's submitted text (read-only, labelled "Submitted")
  - Right panel: editable `st.text_area` pre-populated with the same text (labelled "Reviewer edits")
  - Diff highlighting between left and right rendered using Python's `difflib.HtmlDiff` or equivalent, shown below both panels — additions in green, deletions in red, similar to git diff or Word track changes
- Preparer's submitted version is stored immutably; only the right panel is editable
- Two action buttons:
  - `st.button("Approve")`:
    - If the reviewer made edits: saves reviewer's version as the final approved text
    - Updates log record `status` to `"approved"`
    - Triggers Step 6
  - `st.button("Return for revision")`:
    - Updates log record `status` to `"revision_requested"`
    - Stores reviewer's edited version in the log as `reviewer_version`
    - Preparer view shows a notification banner: "Returned for revision — see reviewer's changes"

**Preparer revision flow (after return):**
- Preparer sees the same side-by-side diff view (their original on the left, reviewer's edits on the right)
- Preparer can accept the reviewer's changes as-is or make further edits in a new `st.text_area`
- `st.button("Resubmit for review")` resets status to `"pending_review"` with the updated text and increments `version`

---

### Step 6 — Logging, Archival & Distribution
**Layer 1 / Deterministic**
**Module**: `modules/logger.py`

**Tasks:**
1. On approval, write final record to `commentary_log.json` with:
   - `commentary_id`: auto-incremented or UUID
   - `version`: integer (increment on revision)
   - `timestamp`: ISO 8601 UTC
   - `preparer`: name/ID (from role selector at session start)
   - `reviewer`: name/ID
   - `period_qtd_start`, `period_qtd_end`, `period_fytd_start`, `period_fytd_end`
   - `qtd_commentary`: final approved text
   - `fytd_commentary`: final approved text
   - `status`: `"approved"`
2. Export final commentary to chosen distribution format:
   - Plain text (`.txt`)
   - Word document (`.docx`) — optional, via `python-docx`
3. Display download buttons in Streamlit for the exported files

**Log schema (JSON):**
```json
{
  "commentaries": [
    {
      "commentary_id": "FY2526-Q3-001",
      "fy_label": "FY25/26",
      "quarter": "Q3",
      "version": 1,
      "timestamp": "2026-01-05T09:32:00Z",
      "preparer": "Min",
      "reviewer": "Reviewer Name",
      "period_qtd_start": "2025-10-01",
      "period_qtd_end": "2025-12-31",
      "period_fytd_start": "2025-04-01",
      "period_fytd_end": "2025-12-31",
      "qtd_commentary": "...",
      "fytd_commentary": "...",
      "qtd_commentary_reviewer_version": "...",
      "fytd_commentary_reviewer_version": "...",
      "status": "approved"
    }
  ]
}
```

`status` lifecycle: `"pending_review"` → `"revision_requested"` → `"pending_review"` (on resubmit) → `"approved"`

`commentary_id` format: `{FY label without slash}-{quarter}-{sequence}` e.g. `FY2526-Q3-001`. Only one record per quarter should reach `"approved"` status at any time.

---

## Role Management

At the top of the Streamlit app, a role selector determines which UI is shown:

```python
role = st.sidebar.radio("I am the:", ["Preparer", "Reviewer"])
```

- **Preparer view**: Steps 1–4 and Checkpoints A, B, C are accessible; Step 5 is hidden
- **Reviewer view**: Only Step 5 (pending review queue) is shown; editing steps are hidden

---

## Session State Map

| Key | Type | Set in | Used in |
|---|---|---|---|
| `reporting_date` | date | Step 0 | Step 1, Step 4, prompts |
| `qtd_start` | date | Step 0 | Step 1, Step 4 prompt |
| `qtd_end` | date | Step 0 | Step 1, Step 4 prompt |
| `fytd_start` | date | Step 0 | Step 1 |
| `fytd_end` | date | Step 0 | Step 1 |
| `fy_label` | str | Step 0 | Step 3 log retrieval, Step 6 log write |
| `quarter` | str | Step 0 | Step 6 log write |
| `qtd_df` | DataFrame | Step 1 | Step 2, Checkpoint A |
| `fytd_df` | DataFrame | Step 1 | Step 2, Checkpoint A |
| `qtd_index_return` | float | Step 1 | Step 2 prompt |
| `fytd_index_return` | float | Step 1 | Step 2 prompt |
| `facts_list` | str | Step 2 | Step 3 prompt |
| `qtd_draft` | str | Step 3 | Checkpoint B |
| `fytd_draft` | str | Step 3 | Checkpoint B |
| `qtd_enriched` | str | Step 4 | Checkpoint C |
| `fytd_enriched` | str | Step 4 | Checkpoint C |
| `qtd_final` | str | Checkpoint C | Step 5, Step 6 |
| `fytd_final` | str | Checkpoint C | Step 5, Step 6 |
| `workflow_stage` | str | Each step | Gate visibility of next step |
| `role` | str | Sidebar | All steps |

---

## LLM Prompt Guidelines

### General
- Each prompt template lives in `prompts/` as a `.txt` file with `{placeholder}` variables
- **Tone**: formal, third-person, neutral
- **Length**: one paragraph of approximately three sentences per commentary (QTD and FYTD each)
- Prompts should instruct the LLM to match the style of the provided past commentary examples
- Include a clear output format instruction: "Return the commentary as a single paragraph of plain prose, approximately three sentences. Do not use headers, bullet points, or markdown formatting."

### Step 2 — Summarization prompt should:
- Be given both QTD and FYTD performance tables simultaneously, with index-level returns included
- Note that components and constituents are derived dynamically from the data — do not assume a fixed list
- Ask the LLM to identify notable movers by judgment (no threshold), at both component and constituent level
- Return a structured list format (numbered or bulleted) for easy side-by-side validation at Checkpoint A

### Step 3 — Drafting prompt should:
- Be provided with 1–2 past commentary examples and instructed to match their tone and structure
- For FYTD: inject prior quarter QTD commentaries labelled by quarter (e.g. "Q1 FY25/26 commentary: ..."); if none (Q1), omit this section entirely
- For FYTD in Q1: instruct the LLM that FYTD and QTD cover the same period, so the FYTD commentary should reflect this

### Step 4 — Enrichment prompt should:
- Inject `qtd_start` and `qtd_end` as explicit date bounds: "Search for commodity market news between {qtd_start} and {qtd_end}"
- Instruct the LLM to weave macro/news context naturally into the existing narrative without overriding the quantitative content
- Keep macro additions concise — the final output should still be approximately one paragraph of three sentences per commentary

---

## Build Order (Recommended)

1. **Date selection UI + period derivation** (Step 0) — foundational; all downstream steps depend on correct dates
2. **Data loading + validation dashboard** (Step 1 + Checkpoint A) — validate CSV computation logic before any LLM work
3. **Performance summarization** (Step 2) — first LLM call, simpler prompt
4. **Commentary drafting** (Step 3 + Checkpoint B) — multi-part LLM call with log retrieval and prior quarter logic
5. **Macro enrichment** (Step 4 + Checkpoint C + submit flow) — LLM + web search with injected date range
6. **Reviewer approval flow with diff view** (Step 5) — role gating, diff rendering, revision loop
7. **Logging and export** (Step 6) — JSON write with full schema, file download

---

## Open Items to Confirm Before Build

- [x] ~~CSV column names and date formats~~ — confirmed, see Data Assumptions
- [x] ~~Return computation method~~ — constituent return derived as contribution ÷ weight, chainlinked
- [x] ~~FY start date~~ — 1 April; FY named after majority calendar year (e.g. FY25/26)
- [x] ~~Quarter boundaries~~ — Q1 Apr–Jun, Q2 Jul–Sep, Q3 Oct–Dec, Q4 Jan–Mar
- [x] ~~Reporting date input~~ — preparer selects month-end date; all period dates derived automatically
- [x] ~~FYTD prior quarters logic~~ — retrieve all approved QTD commentaries in same FY earlier than current quarter; omit section if Q1
- [x] ~~Reviewer UX~~ — direct editing with side-by-side diff view (difflib); preparer can further edit before resubmitting
- [x] ~~Revision loop~~ — reviewer returns → preparer sees diff → edits → resubmits; no LLM re-run required
- [x] ~~One pending commentary at a time~~ — confirmed; one QTD/FYTD pair per quarter in flight
- [x] ~~Commentary length and tone~~ — one paragraph, ~three sentences, formal third-person
- [x] ~~Component/constituent list~~ — derived dynamically from CSV data at runtime; not hardcoded
- [x] ~~Web search date range~~ — injected from `qtd_start` and `qtd_end` session state values
- [ ] Confirm preparer and reviewer names/IDs to include in role selector
- [ ] Confirm distribution output format (plain text sufficient, or Word doc needed)
- [ ] Confirm whether past commentary examples for seeding the log should follow the full JSON schema or a simplified format
