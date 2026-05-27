<!-- Thanks for the PR. Please keep this template; if a section doesn't apply,
write "n/a". -->

## What this changes

<!-- 1-3 sentences. Link an issue if there is one. -->

## Why

<!-- The problem this solves. -->

## How I tested

<!--
Map your testing back to the v3 §13 checklist where possible.
-->

- [ ] Smoke test (3 stages) passes
- [ ] ComfyUI server starts cleanly; node banners visible in `comfy.log`
- [ ] Affected example workflows still load and execute in the UI
- [ ] CLI `--dump-workflow` produces valid JSON
- [ ] CLI single shot succeeds
- [ ] CLI batch with `--limit 2` succeeds (if batch path touched)

## Changelog

- [ ] `CHANGELOG.md` updated under a new or current version section
- [ ] Version bumped in `pyproject.toml` + `__init__.py` + `nodes/__init__.py` if behavior changes

## Risk

<!--
What could break? Specifically:
  * Does this change the cache key in DramaboxLoader (forces re-cold-load)?
  * Does this add a third-party dependency to the CLI?
  * Does this change the schema of an existing node's INPUT_TYPES?
-->
