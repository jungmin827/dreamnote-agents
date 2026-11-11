"""PR 본문의 `노션 일감:` 줄로 노션 일감 페이지를 찾아 작업 보고를 덧붙인다.

보고 형식: 구분선 → 제목 → PR 정보 → 체크박스 브리핑(한 일 ☑, 후속 ☐) → 핵심 정리.
보고 문장의 **굵게**, `코드`, [링크](url)는 노션 서식으로 바꿔 기록한다.
"""
import json
import os
import re
import urllib.error
import urllib.request

TASK_LINE = re.compile(r"^\s*노션 일감\s*:\s*(.*?)\s*$", re.M)
NO_TASK = {"없음", "-", "n/a", "none"}
INLINE_MD = re.compile(r"(\*\*[^*]+\*\*|`[^`]+`|\[[^\]]+\]\(https?://[^)\s]+\))")
TEXT_LIMIT = 2000  # Notion rich text 한 덩어리 최대 길이


def find_task_page(body):
    """(page_id, 사유). page_id가 None이면 사유는 missing(줄 없음) / none(없음으로 표시) / invalid(링크 해석 실패)."""
    match = TASK_LINE.search(body or "")
    if not match:
        return None, "missing"
    value = match.group(1)
    if value.lower() in NO_TASK:
        return None, "none"
    url = re.search(r"https?://[^\s)>\]]+", value)
    if not url:
        return None, "invalid"
    # 노션 링크는 경로 끝이 32자리 페이지 ID다 (제목-ID, 또는 하이픈 포함 UUID)
    path = url.group(0).split("?")[0].split("#")[0].replace("-", "").lower()
    page_id = re.search(r"([0-9a-f]{32})$", path)
    return (page_id.group(1), "ok") if page_id else (None, "invalid")


def notion_configured():
    return bool(os.environ.get("NOTION_TOKEN"))


def notion(method, path, body=None):
    req = urllib.request.Request(
        f"https://api.notion.com/v1/{path}",
        method=method,
        data=json.dumps(body).encode() if body is not None else None,
        headers={"Authorization": f"Bearer {os.environ['NOTION_TOKEN']}",
                 "Notion-Version": "2022-06-28", "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.load(resp)
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"Notion API {e.code}: {e.read().decode(errors='replace')[:300]}") from e


def check_task_page(page_id):
    """페이지가 NOTION_TASK_DB 소속인지 확인하고 (제목, URL)을 돌려준다.
    토큰이 일감 외 DB에도 접근할 수 있으므로, 지정된 DB 밖의 페이지에는 쓰지 않는다."""
    page = notion("GET", f"pages/{page_id}")
    allowed = (os.environ.get("NOTION_TASK_DB") or "").replace("-", "").lower()
    parent = (page.get("parent") or {}).get("database_id", "").replace("-", "").lower()
    if allowed and parent != allowed:
        raise RuntimeError(f"Task DB 소속 페이지가 아니라 쓰지 않음 (parent={page.get('parent')})")
    title = next(("".join(t.get("plain_text", "") for t in prop.get("title", []))
                  for prop in page.get("properties", {}).values() if prop.get("type") == "title"), "")
    return title or "(제목 없음)", page["url"]


def text(content, url=None, bold=False, code=False):
    item = {"type": "text", "text": {"content": content[:TEXT_LIMIT]}}
    if url:
        item["text"]["link"] = {"url": url}
    if bold or code:
        item["annotations"] = {"bold": bold, "code": code}
    return item


def rich(line):
    """인라인 마크다운(**굵게**, `코드`, [텍스트](url))을 Notion rich text로 바꾼다."""
    items = []
    for part in INLINE_MD.split(line):
        if not part:
            continue
        if part.startswith("**") and part.endswith("**"):
            items.append(text(part[2:-2], bold=True))
        elif part.startswith("`") and part.endswith("`"):
            items.append(text(part[1:-1], code=True))
        elif part.startswith("["):
            label, url = re.match(r"\[([^\]]+)\]\(([^)]+)\)", part).groups()
            items.append(text(label, url))
        else:
            items.append(text(part))
    return items


def block(kind, rich_text, **extra):
    return {"object": "block", "type": kind, kind: {"rich_text": rich_text, **extra}}


def build_blocks(repo, pr, report, date, merged_by, reviewers):
    """report: {"done": [...], "todo": [...], "summary": "..."}"""
    meta = [
        text(f"{repo}#{pr['number']} {pr['title']}", pr["url"]),
        text(" · "), text(pr["headRefName"], code=True), text(" → "), text(pr["baseRefName"], code=True),
        text(f" · +{pr['additions']} −{pr['deletions']} · 리뷰 {', '.join(reviewers) or '-'}"
             f" · 머지 {merged_by or '(머지 전)'}"),
    ]
    return [
        {"object": "block", "type": "divider", "divider": {}},
        block("heading_3", [text(f"📝 작업 보고 · {date} · PR #{pr['number']}")]),
        block("paragraph", meta),
        *(block("to_do", rich(item), checked=True) for item in report["done"]),
        *(block("to_do", rich(item), checked=False) for item in report["todo"]),
        block("callout", rich(report["summary"]), icon={"type": "emoji", "emoji": "💡"}),
    ]


def append_blocks(page_id, blocks):
    notion("PATCH", f"blocks/{page_id}/children", {"children": blocks})
