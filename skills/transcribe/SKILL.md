---
name: transcribe
description: Obtain text from supplied audio or video. Use as an input adapter for research, archival, or analysis; it does not perform research or decide where findings belong.
---

# Transcribe

Use this skill only to obtain a transcript. The calling workflow retains ownership of research scope, synthesis, artifact placement, and disposition.

## Choose the lightest source route

- **YouTube research source:** add the URL directly to NotebookLM when its native indexing is sufficient. Do not download merely to create a duplicate transcript.
- **Video archival:** when frames plus a vault raw artifact are required and a `video-ingest` skill is installed, use it; it prefers native captions and has its own transcription fallback. That skill is not part of this package.
- **Video URL requiring separate text:** follow the ordered routes below.
- **Local audio/video:** use the standalone CLI below.

## Video URL routes

Try each route in order without asking the user. A missing tool, sign-in, or other failure moves to the next route. Name the route that produced the text and retain the original URL as provenance.

1. **Captions:** If `yt-dlp` is installed, fetch human captions first with `--skip-download --write-subs --sub-langs "en.*"`. If no non-empty caption file results, fetch automatic captions with `--skip-download --write-auto-subs --sub-langs en-orig`. For another language use its language code and its `-orig` form. Judge each attempt by the non-empty caption file, not the exit code; never request automatic captions as `en`.
2. **NotebookLM:** Create a temporary notebook, add the URL, and export the source's indexed text. Delete only that newly created notebook after the attempt, including on failure; never delete a pre-existing user notebook.
3. **On-device transcription:** Download the audio and run the bundled local CLI below.

If a `youtube` skill with its own transcript procedure is installed, follow it for the captions and NotebookLM routes. If all three routes fail, report each route and its error and state that the video was not read.

## Local CLI

The CLI is a runtime-detected optional integration bundled at `tools/apple-speech`. It requires macOS 26+ and uses on-device Apple Speech; when that route is unsupported or unavailable, report the limitation and select another input route. It has no network-host, API-key, queue, or persistent-state dependency.

Run its launcher by its path from the caller's working directory; do not change into the skill directory first, so relative media and output paths name the caller's files. `<skill-dir>` is the installed directory containing this `SKILL.md`. The launcher resolves the bundled package, builds the release executable when needed, and forwards all arguments unchanged:

```bash
"<skill-dir>/tools/apple-speech/run-transcribe.sh" <media-file> --output <transcript.md> --format markdown --language en-US
```

Use `--format json` when a downstream tool needs structured segments. Both formats retain source path, locale, engine identifier, and timestamps; JSON also retains per-segment mean confidence when Apple Speech supplies it.

Do not create a research output, raw vault record, or wiki article merely because transcription succeeded. Return the transcript path and provenance to the calling workflow.
