"""Check an anonymized release log. No network access, no live form submissions."""
import json
import sys
from pathlib import Path


def check(report):
    if not isinstance(report, dict):
        raise ValueError("Expected an object")
    issues = []

    def expect(data, key, wanted=True, scope="site"):
        value = data.get(key)
        if value is None:
            issues.append(f"Нет данных: {scope}.{key}")
        elif type(value) is not type(wanted) or value != wanted:
            issues.append(f"Проверить: {scope}.{key}")

    for key in ("https", "favicon_light", "favicon_dark", "policy_matches",
                "archive_excluded", "redirects_ok", "webmaster_verified",
                "sitemap_checked", "form_consent_separate", "cookie_settings_reopen"):
        expect(report, key)
    for service in ("metrika", "webvisor"):
        expect(report, service)
    states = report.get("analytics_requests")
    if not isinstance(states, dict):
        states = {}
    for state in ("first", "reject", "accept", "withdraw"):
        expect(states, state, state == "accept", "analytics_requests")
    for key in ("choice_recorded", "fields_masked", "no_personal_data_in_events",
                "no_stale_goals", "email_click_separate"):
        expect(report, key)

    pages = report.get("pages")
    inventory = report.get("expected_pages")
    if not isinstance(pages, dict) or not pages:
        issues.append("Нет данных: pages")
        pages = {}
    if not (isinstance(inventory, list) and inventory and
            all(isinstance(i, str) and i.strip() for i in inventory) and
            len(set(inventory)) == len(inventory) and set(inventory) == set(pages)):
        issues.append("Проверить: expected_pages")
    home = pages.get("/")
    if not isinstance(home, dict) or home.get("form") is not True:
        issues.append("Проверить: home.form")
    for path, page in pages.items():
        if not isinstance(page, dict) or page.get("kind") not in ("commercial", "info"):
            issues.append(f"Проверить: {path}.kind")
            continue
        if type(page.get("form")) is not bool:
            issues.append(f"Нет данных: {path}.form")
            continue
        if page["kind"] == "commercial":
            expect(page, "form", True, path)
        dest = "local" if page["form"] else "home"
        for device in ("phone", "desktop"):
            expect(page, device, dest, path)
        if page["form"]:
            expect(page, "received", True, path)
            expect(page, "delivered", True, path)
            expect(page, "success_hits", 1, path)
            expect(page, "error_hits", 0, path)
            expect(page, "works_after_reject", True, path)
            if "segment_hits" in page:
                expect(page, "segment_hits", 1, path)
    return issues


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("Usage: release.py report.json")
    try:
        problems = check(json.loads(Path(sys.argv[1]).read_text(encoding="utf-8-sig")))
    except (OSError, ValueError) as error:
        sys.exit(f"Ошибка чтения: {error}")
    print("\n".join(problems) or "В предоставленном журнале расхождений нет. Сайт не открывался.")
    sys.exit(int(bool(problems)))
