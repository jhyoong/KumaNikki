import hashlib
import re

from bs4 import BeautifulSoup


def extract_body(email: dict) -> str:
    body_values = email.get("bodyValues", {})
    text_parts = email.get("textBody", [])
    if text_parts:
        part_id = text_parts[0].get("partId")
        if part_id and part_id in body_values:
            return body_values[part_id].get("value", "")

    html_parts = email.get("htmlBody", [])
    if html_parts:
        part_id = html_parts[0].get("partId")
        if part_id and part_id in body_values:
            return html_to_text(body_values[part_id].get("value", ""))

    return ""


def html_to_text(html: str) -> str:
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup.find_all(["style", "script"]):
        tag.decompose()
    for img in soup.find_all("img"):
        width = img.get("width", "")
        height = img.get("height", "")
        if width in ("1", "0") or height in ("1", "0"):
            img.decompose()
    return soup.get_text(separator="\n", strip=True)


def collapse_quotes(text: str) -> str:
    lines = text.split("\n")
    result = []
    in_quote = False
    for line in lines:
        if line.startswith(">"):
            if not in_quote:
                in_quote = True
            continue
        if in_quote and line.strip() == "":
            continue
        in_quote = False
        result.append(line)
    return "\n".join(result).strip()


FOOTER_PATTERNS = [
    re.compile(r"(?i)^.*unsubscribe.*$", re.MULTILINE),
    re.compile(r"(?i)^.*you received this.*$", re.MULTILINE),
    re.compile(r"(?i)^.*opt[\s-]?out.*$", re.MULTILINE),
    re.compile(r"(?i)^.*manage.*preferences.*$", re.MULTILINE),
    re.compile(r"(?i)^.*view.*in.*browser.*$", re.MULTILINE),
]


def strip_footers(text: str) -> str:
    for pattern in FOOTER_PATTERNS:
        text = pattern.sub("", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def normalize_email(email: dict) -> str:
    body = extract_body(email)
    body = collapse_quotes(body)
    body = strip_footers(body)
    return body.strip()


def body_hash(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()
