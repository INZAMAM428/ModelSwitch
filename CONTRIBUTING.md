# Contributing

Start with a small reproducible case. Use synthetic prompts and remove credentials, private answers and endpoints from all fixtures. Keep provider integrations behind the common session interface. Include a test for missing evidence or failure in addition to the successful path.

1. Create a branch and install the development dependencies from the README.
2. Run `python -m pytest -q`. For frontend changes, run the Next build, package the UI and regenerate the offline report.
3. Install Playwright and Chromium, then run `python tools/browser.py` with port 8123 available.
4. Explain the change, its measurement impact and how to reverse it in your pull request.

Preserve recorded observations. Add new run files with their exact inputs when updating a benchmark. Never invent measurements or convert an infrastructure failure into a score.
