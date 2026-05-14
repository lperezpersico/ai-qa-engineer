import json
import os

import anthropic

MODEL = "claude-3-5-sonnet-20241022"


def _client() -> anthropic.Anthropic:
    return anthropic.Anthropic(api_key=os.environ.get("ANTHROPIC_API_KEY"))


def _strip_fences(text: str) -> str:
    text = text.strip()
    if text.startswith("```"):
        lines = text.split("\n")
        text = "\n".join(lines[1:])
        text = text.rstrip("`").strip()
    return text


def generate_test_script(
    dom_snapshot: str, description: str, url: str, screenshots_dir: str
) -> str:
    prompt = f"""You are an expert Playwright automation engineer.

Write a complete Python script using playwright.sync_api that tests the following:

Test description:
{description}

Target URL: {url}

DOM summary of the page (use these selectors — prefer id, data-testid, aria-label in that order):
{dom_snapshot}

Screenshots directory (use this exact absolute path): {screenshots_dir}

Requirements:
- Import only from playwright.sync_api and stdlib
- Use the __main__ pattern — no pytest, no fixtures
- Launch Chromium headless, navigate to {url}
- Implement the test described above
- After each meaningful action (click, fill, submit, navigation), save a screenshot:
    page.screenshot(path="{screenshots_dir}/step_1.png")
    page.screenshot(path="{screenshots_dir}/step_2.png")
    ... and so on, incrementing the number
- On success print "PASSED" and call sys.exit(0)
- Wrap the test body in try/except; on any exception print the error, take a failure screenshot, and call sys.exit(1)

Return ONLY the Python code. No markdown fences. No explanation."""

    msg = _client().messages.create(
        model=MODEL,
        max_tokens=4096,
        messages=[{"role": "user", "content": prompt}],
    )
    return _strip_fences(msg.content[0].text)


def analyze_failure(script: str, error: str, dom_snapshot: str) -> dict:
    prompt = f"""You are debugging a failed Playwright test. Analyze what went wrong.

Failed script:
```python
{script}
```

Error output:
{error}

Current DOM snapshot:
{dom_snapshot}

Return ONLY a valid JSON object with exactly these fields:
{{
  "failed_line": "the exact line or code fragment that caused the failure",
  "reason": "why it failed — selector mismatch, timing issue, wrong assertion, etc.",
  "suggested_fix": "the specific code change needed"
}}

Return only the JSON. No markdown. No explanation."""

    msg = _client().messages.create(
        model=MODEL,
        max_tokens=1024,
        messages=[{"role": "user", "content": prompt}],
    )
    text = _strip_fences(msg.content[0].text)
    return json.loads(text)


def fix_test_script(script: str, analysis: dict) -> str:
    prompt = f"""You are an expert Playwright automation engineer fixing a failing test.

Original script:
```python
{script}
```

Failure analysis:
- Failed line: {analysis.get('failed_line', 'unknown')}
- Reason: {analysis.get('reason', 'unknown')}
- Suggested fix: {analysis.get('suggested_fix', 'unknown')}

Apply the fix. Keep all existing functionality and all screenshot calls intact.

Return ONLY the corrected Python code. No markdown fences. No explanation."""

    msg = _client().messages.create(
        model=MODEL,
        max_tokens=4096,
        messages=[{"role": "user", "content": prompt}],
    )
    return _strip_fences(msg.content[0].text)
