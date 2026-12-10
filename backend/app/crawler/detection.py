"""Recognising pages the crawler must not try to get past: logins, CAPTCHAs/bot checks, paywalls.

When one of these is detected the page is recorded as blocked and left alone. There is no attempt
to solve, evade or work around it.
"""

import re

_CHALLENGE = re.compile(
    r"g-recaptcha|recaptcha/api|hcaptcha\.com|h-captcha|challenges\.cloudflare\.com|cf-chl-|cf_chl_|"
    r"turnstile|datadome|px-captcha|perimeterx|captcha-delivery|arkoselabs|funcaptcha|"
    r"verify you are (a )?human|are you a robot|unusual traffic|bot detection",
    re.IGNORECASE,
)
_CHALLENGE_TITLE = re.compile(
    r"just a moment|attention required|access denied|captcha|security check|bot", re.IGNORECASE
)
_PAYWALL = re.compile(
    r"subscribe to (continue|read)|to continue reading|subscribers only|for subscribers|paywall|"
    r"you have reached your (free )?article limit",
    re.IGNORECASE,
)
_LOGIN_TITLE = re.compile(r"\b(sign ?in|log ?in|login|anmelden|connexion|iniciar sesi[oó]n)\b", re.IGNORECASE)
_PASSWORD_INPUT = re.compile(r"<input[^>]+type=[\"']?password", re.IGNORECASE)


def detect_block(status_code: int | None, title: str, html: str, text: str) -> str | None:
    """A human-readable reason if the page is a login, bot check or paywall; otherwise None."""
    head = html[:200_000]
    if status_code == 401:
        return "The page requires a login"
    if _CHALLENGE.search(head) or (status_code in (403, 429, 503) and _CHALLENGE_TITLE.search(title or "")):
        return "The site shows a CAPTCHA or bot check"
    if status_code == 403:
        return "The site refused access (403)"
    if _PASSWORD_INPUT.search(head) and (len(text.strip()) < 1500 or _LOGIN_TITLE.search(title or "")):
        return "The page requires a login"
    if _PAYWALL.search(text[:20_000]):
        return "The page is behind a paywall"
    return None
