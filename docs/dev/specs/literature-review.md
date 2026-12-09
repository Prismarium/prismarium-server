# Literature review

- **Status:** deprecated. A legacy prototype, reachable only through the API.
- **Modules:** `coordinator.py`, `agents/analysis_agent.py`, `agents/report_agent.py`, `storage/models/agent_models.py`
- **Verified against code:** `main` at `d16891d`; read `coordinator.py`, the `/review` routes and `_run_review` in
  `server/app.py`, `agents/report_agent.py`, and `assess_relevance` and `analyze` in `agents/analysis_agent.py`,
  and checked against `tests/unit/core/coordinator/` and `tests/unit/server/test_review_route.py`

## Goal

A one-off topic scan, from before research streams existed: given a topic, collect papers from the academic
sources, keep the ones a language model judges to be about it, summarize each from its abstract, and write one
Markdown report that lists them.

It is not an academic literature review. It reads titles and abstracts, never a paper's full text, and checks
nothing in the papers. The only thing a paper is judged against is the topic string in the request: there are no
inclusion criteria and no research question.

No client calls it: the CLI has no review command, and neither the web UI nor the desktop app uses `POST /review`.
The supported way to follow a topic is a [research stream](research-streams.md). The summarizing code is meant to be
reused for what streams found on the [welcome page](welcome-page.md), and the name "review" is to be retired; see the
[roadmap](../roadmap.md).

## Requirements

**Job**

- **R1.** `POST /review` with `{topic, sources?, limit?, include_authors?}` (a key it does not know, such as the removed
  `zotero_only`, is ignored) returns 202 with a `job_id` and status
  `pending`, and runs the review in the background. `GET /review/{job_id}` returns the status (`pending`,
  `running`, `done`, `error`), `papers_analyzed`, `authors_found`, `output_file`, `content_html` and `errors`; an
  unknown job is 404. Jobs are kept in memory and are lost on restart.
- **R2.** `sources` and `limit` default to `search.sources` and `search.default_limit`. The report is written to
  `<output.directory>/literature_review_<topic>.md`, the topic with spaces and slashes replaced by `_`; the directory is
  created when it does not exist.
- **R3.** When the review succeeds, the report is also rendered to HTML in `content_html`. A failure to render is
  logged and leaves `content_html` empty; the job is still `done`.

**Pipeline**

- **R4.** When any requested source is an internet source and the machine is offline, the review stops at once with
  the error `Offline — selected sources require internet access`. A review over local sources only (Zotero) does not.
- **R5.** The sources are searched with the topic and the limit. No papers is a failure with `No papers found for
  the given query`.
- **R6.** Each paper's title and abstract are judged against the topic by the language model, which answers one of
  `HIGHLY_RELEVANT`, `RELEVANT`, `SOMEWHAT_RELEVANT` or `NOT_RELEVANT`. The first three keep the paper. When no
  paper is kept the review fails with `No relevant papers found for topic '<topic>' after relevance assessment`.
- **R7.** A paper whose judgement cannot be obtained (the model gives no answer, or the call raises) is kept as not
  assessed, and the review warns how many were kept that way. When that is the case for every paper, the review
  fails with an error that says relevance could not be assessed because the model gave no usable answer (none, or a level it does not know), not with "no
  relevant papers". An answer that cannot be parsed into a level counts as not relevant.
- **R8.** When `sources.zotero.auto_save_papers` is switched on (it is off by default), each kept paper whose title (case-insensitively) equals the title
  of a result of a Zotero search for it is counted as existing and left out. A failed check treats every paper as
  new and adds a warning.
- **R9.** The remaining papers are summarized: the model's summary when it gives one (analysis confidence 0.8), the
  abstract otherwise, cut to 500 characters with an ellipsis when longer (confidence 0.5).
- **R10.** When Zotero auto-saving is switched on, new papers whose `confidence_score` (set by the search) is at or
  above `sources.zotero.min_confidence_for_save` (default 0.5) are saved to a collection named after the topic, or
  `sources.zotero.auto_save_collection` (default `Prismarium Discoveries`) when the topic is empty; the collection is
  created when it does not exist, each item is tagged `Prismarium-Discovery`, `Confidence-<score>`, `Source-<source>` and
  `Topic-<topic>`, and `pipeline_metadata.saved_to_zotero` is the number saved. A failure adds a warning, and the
  papers are reported as unsaved.
- **R11.** The report is Markdown: a title, an executive summary, the methodology (query, sources, number of papers,
  date, time per paper), one section per paper (authors, summary, key findings, methodology, a Connected Papers
  link, the analysis confidence), the top five authors, an analysis summary, and a bibliography. With
  `include_authors` a per-author research directory is appended. The executive summary only states the number of
  papers and of authors. A paper's key findings are the first sentence of its summary when the summary mentions
  "findings" or "results", and otherwise the fixed text "Key findings extracted from analysis"; its methodology is
  always one of two fixed phrases ("Methodology identified in analysis" when the summary mentions "method" or
  "approach", otherwise "Methodology analysis from abstract"). Nothing is extracted from the paper.
- **R12.** The job's result is `done` with the counts when the report was written, and `error` with the messages
  otherwise. An exception anywhere in the pipeline is caught and becomes an `error`.

## Non-goals

Searching the vault (that is [Search](search.md)), keeping the papers in the vault, and re-running on a schedule.

## Interfaces

- Routes: `POST /review`, `GET /review/{job_id}`; the CLI has no review command.
- Configuration: `search.sources`, `search.default_limit`, `output.directory`, the language-model settings
  (`llm.max_concurrent_inferences` is the number of model calls the analysis step runs at once),
  `[sources.zotero]`.
- Related components: `SearchAgent`, `AnalysisAgent`, `ReportAgent`, `ZoteroAgent`.

## Acceptance

| Requirement | Test |
|---|---|
| R1 | `test_starting_a_review_answers_202_with_a_pending_job_that_can_be_polled`, `test_polling_an_unknown_job_is_404`, `test_review_route_threads_include_authors_true_into_review_config`, `test_review_route_include_authors_defaults_to_false` (`test_review_job.py`, `test_review_route.py`), `test_a_review_request_ignores_the_removed_zotero_only_key` (`test_review_job.py`) |
| R2 | `test_sources_and_limit_default_to_the_search_configuration`, `test_a_request_can_name_its_own_sources_and_limit`, `test_the_report_file_is_named_from_the_topic_inside_the_output_directory`, `test_the_report_is_written_into_a_directory_that_does_not_exist_yet`, `test_the_report_is_written_into_a_directory_that_exists` (`test_workflow.py`) |
| R3 | `test_a_successful_review_is_done_with_its_counts_and_the_report_as_html`, `test_a_report_that_cannot_be_rendered_leaves_the_html_empty_and_the_job_done` |
| R4 | `test_offline_arxiv_fails`, `_semanticscholar_`, `_mixed_sources_`, `_openlibrary_`, `_googlebooks_fails`, `test_offline_zotero_only_does_not_fail_early`, `test_online_arxiv_not_blocked` |
| R5 | `test_run_review_no_papers_found` |
| R6 | `test_run_review_with_irrelevant_papers`, `test_run_review_successful_workflow`, `test_the_first_three_levels_keep_a_paper_and_the_fourth_discards_it`, `test_the_prompt_names_the_topic_the_title_and_the_abstract` (`test_review_pipeline_gaps.py`) |
| R7 | `test_run_review_with_relevance_assessment_error` (an error that escapes the assessment keeps the paper), `test_a_model_that_answers_nothing_fails_the_review_with_a_message_about_the_model`, `test_a_model_that_raises_fails_the_review_the_same_way`, `test_papers_the_model_could_not_judge_are_kept_next_to_ones_it_judged_and_a_warning_says_so` (`test_workflow.py`), `test_a_model_that_gives_no_answer_gives_an_unknown_level`, `test_a_call_that_raises_gives_an_unknown_level_instead_of_raising`, `test_an_answer_with_no_recognizable_level_counts_as_not_relevant` |
| R8 | `test_check_zotero_duplicate_simple*`, `test_duplicate_checking_error_with_debug`, `test_the_switch_in_the_configuration_builds_the_agent`, `test_with_the_switch_off_there_is_no_agent_and_nothing_is_saved` (`test_review_saves_to_zotero.py`) |
| R9 | `test_the_models_summary_is_used_when_it_gives_one`, `test_without_a_model_summary_the_abstract_is_used`, `test_a_long_abstract_is_cut_to_500_characters_with_an_ellipsis`, `test_analysis_counts_papers_and_distinct_authors` |
| R10 | `test_save_papers_to_zotero_*`, `test_a_review_saves_its_kept_papers_into_a_collection_named_for_the_topic`, `test_papers_below_the_configured_confidence_are_not_saved`, `test_a_lower_configured_confidence_lets_the_same_papers_through`, `test_an_empty_topic_saves_into_the_configured_collection`, `test_a_paper_that_passes_the_search_carries_its_confidence_score` (`test_review_saves_to_zotero.py`) |
| R11 | `test_the_report_has_the_sections_a_reader_expects`, `test_the_report_lists_only_the_top_five_authors`, `test_the_report_carries_a_bibliography_with_at_most_three_authors_then_et_al`, `test_a_research_directory_is_appended_only_when_asked_for` |
| R12 | `test_run_review_main_exception_handling`, `test_run_review_successful_workflow`, `test_a_failed_review_is_an_error_with_the_coordinators_messages`, `test_an_exception_anywhere_in_the_job_becomes_an_error` |

## Known gaps

- The executive summary, and each paper's key findings and methodology, are placeholders and not analysis (R11). The
  report does not compare or synthesize papers; its footer says that themes and author networks are future work.
- Relevance is judged from the title and abstract against the topic string alone (R6).
- No client uses the routes, and the name "review" promises more than the report delivers.

## Related

[Research streams](research-streams.md), [Source discovery](source-discovery.md),
[Literature review report](../ontology.md#literaturereviewreport), [Job](../ontology.md#job).
