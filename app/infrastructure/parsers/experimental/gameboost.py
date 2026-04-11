import json
from urllib.parse import unquote

import requests
from playwright.sync_api import sync_playwright, TimeoutError as PlaywrightTimeoutError

BASE_URL = "https://gameboost.com/ru/counter-strike-2/skins"
TARGET_URL = "https://gameboost.com/ru/counter-strike-2/skins?page=2"

UA = (
    "Mozilla/5.0 (Linux; Android 6.0; Nexus 5 Build/MRA58N) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/146.0.0.0 Mobile Safari/537.36"
)


def get_cookies_with_playwright(headless: bool = False) -> list[dict]:
    with sync_playwright() as p:
        browser = p.chromium.launch(
            headless=headless,
            args=["--disable-blink-features=AutomationControlled"],
        )

        context = browser.new_context(
            locale="ru-RU",
            user_agent=UA,
            viewport={"width": 412, "height": 915},
        )

        page = context.new_page()
        page.goto(BASE_URL, wait_until="domcontentloaded", timeout=90000)

        try:
            page.wait_for_load_state("load", timeout=15000)
        except PlaywrightTimeoutError:
            pass

        # Ждем, пока Cloudflare / сайт выставит нужные куки
        page.wait_for_timeout(8000)

        cookies = context.cookies(BASE_URL)

        browser.close()
        return cookies


def build_requests_session(cookies: list[dict]) -> requests.Session:
    session = requests.Session()

    session.headers.update({
        "accept": "text/html, application/xhtml+xml",
        "accept-language": "ru,ru-RU;q=0.9,en-US;q=0.8,en;q=0.7",
        "cache-control": "no-cache",
        "pragma": "no-cache",
        "priority": "u=1, i",
        "referer": "https://gameboost.com/ru/counter-strike-2/skins",
        "sec-ch-ua": '"Chromium";v="146", "Not-A.Brand";v="24", "Google Chrome";v="146"',
        "sec-ch-ua-mobile": "?1",
        "sec-ch-ua-platform": '"Android"',
        "sec-fetch-dest": "empty",
        "sec-fetch-mode": "cors",
        "sec-fetch-site": "same-origin",
        "user-agent": UA,
        "x-inertia": "true",
        "x-inertia-except-once-props": "ziggy_ssr_routes",
        "x-inertia-infinite-scroll-merge-intent": "append",
        "x-inertia-partial-component": "main/cs-skins/index/page",
        "x-inertia-partial-data": "csSkins",
        "x-inertia-version": "3df20cadddcb1d19c1c1acddc1335ef3",
        "x-requested-with": "XMLHttpRequest",
    })

    xsrf_cookie_value = None

    for cookie in cookies:
        name = cookie["name"]
        value = cookie["value"]
        domain = cookie.get("domain")
        path = cookie.get("path", "/")

        if name == "XSRF-TOKEN":
            xsrf_cookie_value = value

        # переносим ВСЕ куки, а не только 4 штуки
        session.cookies.set(
            name,
            value,
            domain=domain,
            path=path,
        )

    if xsrf_cookie_value:
        # В cookie значение URL-encoded, а в x-xsrf-token нужен decoded вариант
        session.headers["x-xsrf-token"] = unquote(xsrf_cookie_value)

    return session


def fetch_page_with_requests(session: requests.Session, url: str) -> requests.Response:
    response = session.get(url, timeout=30)
    return response


if __name__ == "__main__":
    cookies = get_cookies_with_playwright(headless=False)

    print("cookies from playwright:")
    print(json.dumps(
        [
            {
                "name": c.get("name"),
                "domain": c.get("domain"),
                "path": c.get("path"),
                "value_preview": (c.get("value", "")[:80] + "...") if len(c.get("value", "")) > 80 else c.get("value", ""),
            }
            for c in cookies
        ],
        ensure_ascii=False,
        indent=2,
    ))

    session = build_requests_session(cookies)
    response = fetch_page_with_requests(session, TARGET_URL)

    print("status:", response.status_code)
    print("content-type:", response.headers.get("content-type"))

    if response.status_code != 200:
        print(response.text[:2000])
        response.raise_for_status()

    try:
        data = response.json()
        print(json.dumps(data, ensure_ascii=False, indent=2)[:4000])
    except Exception:
        print(response.text[:4000])
