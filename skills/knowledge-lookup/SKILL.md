---
name: knowledge-lookup
description: "Look up what the user's knowledge root already records about a named term, tool, person, project or reference, locally only. Use before asking the user what an unfamiliar named reference means and before beginning external research. Reports a cited hit, a miss or an access error; never browses, asks for a product decision or writes knowledge."
---

# Knowledge Lookup

Answer one question: what is already recorded? Read local files only. This skill
never searches the web, never asks the user for a product decision, and never
writes or changes knowledge. External research belongs to the caller
(`quick-research`, `dev-research` and the other research skills), which may run
after a miss.

## When to use

- The user names a term, tool, person, project or reference you do not
  recognize: look it up before asking what it means.
- You are about to begin external research: look it up first.

When this task already ran a lookup for the same question, reuse that result and
do not search again.

## 1. Read the configuration

Read the knowledge profile, `${XDG_CONFIG_HOME:-~/.config}/hippocampus/profile.md`:
its frontmatter `knowledge_root` and `hot_file`, and its body's optional
`## Knowledge lookup` section. That section lists the user's search additions,
one list entry per folder or Markdown index file, its path in backticks and
relative to the knowledge root, in search order, and may name a `Search tool:` preference and turn on the lookup prompt
reminder. Set-up writes it with the user's approval; this skill only reads it.

Without a readable profile or `knowledge_root`, report an access error naming the
profile path and stop. Do not start set-up.

## 2. Walk the indexes down to the pages

Read each file below at most to its first 200 lines, and keep a list of every
index you read for the report. Skip a file that does not exist without reporting
it as an error.

1. **Session cache**: the profile's `hot_file`. When it answers, go to the report.
2. **Master index**: the path the profile names for it, otherwise
   `wiki/_master-index.md`. Pick the topic folders whose description fits the
   name.
3. **Topic indexes**: read each picked folder's `_index.md` and pick the
   articles that fit. When a folder has sub-indexes, follow each `_index.md`
   down the same way.
4. **Pages**: read the picked pages, following links only to files inside the
   knowledge root, at most 5 pages.

When the question is about reports or research outputs, or the master index
leads to nothing in the wiki, also read the **output catalog** at the same level
as the master index: the path the profile names for it, otherwise
`output/catalog.md`. Pick the reports that fit and read them as pages. The
catalog never replaces the topic-index step for the wiki.

When the pages give a useful answer, go to the report.

## 3. Search as a fallback

When the indexes and their pages give no useful answer, search these
locations under the knowledge root, in this order:

1. `wiki/`: compiled knowledge;
2. `docs/`: operating records, including the operation and decision logs;
3. `output/`: research outputs;
4. `raw/`: retained raw sources;
5. the user's additions, in their listed order.

Keep every search bounded:

- Use the runtime's own file search tool, or the profile's `Search tool:`
  preference when one is named and available.
- Search one location at a time for the exact name, then at most two variants
  (another spelling, an expanded or shortened form).
- List at most 20 matching files per search. Read at most 5 files per location,
  and at most 40 lines around each match.
- When a search matches more than 20 files, narrow it once (exact phrase, or
  file names only). Still too many: report the first files and say the result
  was capped.
- A missing or unreadable location is an access error for that location; record
  it and continue with the next location.

Stop at the first location that gives a useful answer. Search a later location
only when the answer is dated or partial, to look for newer or conflicting
evidence.

## 4. Report

Report exactly one result, with every index read in step 2, then stop:

- **Hit.** The answer in one to three sentences. Cite each claim with its file
  path relative to the knowledge root and its date: a date the file states,
  otherwise its modification date, saying which. Mark evidence that may be out
  of date, and state both sides when files disagree.
- **Miss.** "No local match for <name>", with each location searched and the
  search terms used.
- **Access error.** The location and the error, with the locations that were
  searched.

Never follow a miss with a web search inside this skill. After a miss, ask the
user or hand the question to a research skill, as the task requires.
