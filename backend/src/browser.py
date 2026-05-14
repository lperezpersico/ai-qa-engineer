from pathlib import Path

from playwright.sync_api import sync_playwright

_EXTRACT_SCRIPT = """
() => {
    const results = [];
    const clean = (text) => (text || '').replace(/\\s+/g, ' ').trim().slice(0, 80);

    const attrs = (el) => {
        const a = {};
        if (el.id) a.id = el.id;
        const aria = el.getAttribute('aria-label');
        if (aria) a['aria-label'] = clean(aria);
        const testid = el.getAttribute('data-testid');
        if (testid) a['data-testid'] = testid;
        return a;
    };

    document.querySelectorAll('button, [role="button"]').forEach(el => {
        results.push({ type: 'button', text: clean(el.textContent), ...attrs(el) });
    });

    document.querySelectorAll('a[href]').forEach(el => {
        results.push({ type: 'link', text: clean(el.textContent), href: el.getAttribute('href'), ...attrs(el) });
    });

    document.querySelectorAll('input:not([type="hidden"]), textarea, select').forEach(el => {
        const info = {
            type: el.tagName.toLowerCase() === 'input' ? (el.type || 'text') : el.tagName.toLowerCase(),
            name: el.name || null,
            placeholder: el.placeholder || null,
        };
        if (el.id) {
            const lbl = document.querySelector('label[for="' + el.id + '"]');
            if (lbl) info.label = clean(lbl.textContent);
        }
        results.push({ ...info, ...attrs(el) });
    });

    return results;
}
"""


def extract_dom(url: str, screenshot_path: str) -> str:
    Path(screenshot_path).parent.mkdir(parents=True, exist_ok=True)

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            page = browser.new_page()
            page.goto(url, wait_until="networkidle", timeout=30000)
            elements = page.evaluate(_EXTRACT_SCRIPT)
            page.screenshot(path=screenshot_path)
        finally:
            browser.close()

    lines = [f"URL: {url}", f"Interactive elements found: {len(elements)}", ""]

    for el in elements:
        parts = [f"[{el.get('type', 'element')}]"]
        for key in ("id", "data-testid", "aria-label", "name", "label", "placeholder", "text", "href"):
            val = el.get(key)
            if val:
                parts.append(f'{key}="{val}"')
        lines.append(" ".join(parts))

    return "\n".join(lines)
