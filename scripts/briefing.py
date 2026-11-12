#!/usr/bin/env python3
"""평일 아침 브리핑: 아젠다(scripts/agendas/)마다 Claude로 보고를 만들어 Slack DM으로 보낸다.

사용법
  briefing.py                  전체 아젠다 실행 → POST_AT에 DM 게시 (평일 하루 한 번, CUTOFF_HOUR 이후엔 건너뜀)
  briefing.py news servers     지정한 아젠다만 바로 실행 (요일·시각·중복 확인 없음)
  briefing.py --dry-run ...    게시하지 않고 메시지를 출력
  briefing.py --check          토큰(키체인)·Slack·Notion·SSH 연결 확인

토큰은 환경 변수가 없으면 macOS 키체인(서비스 dreamnote-agent)에서 읽는다. 저장은 ops/set-secret.sh.
환경 변수
  BRIEFING_SLACK_USER  보고를 받을 Slack 사용자 ID. 기본 U0ACBQY56HY
  BRIEFING_STATE_DIR   스냅샷·실행 기록 폴더. 기본 ~/Library/Application Support/dreamnote-agent
  CLAUDE_MODEL         기본 claude-sonnet-5-5
"""
import argparse
import datetime as dt
import importlib
import json
import os
import subprocess
import sys
import time
import traceback
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

from agendas import AGENDAS
from common import post_slack

KST = dt.timezone(dt.timedelta(hours=9))
SECRETS = ("ANTHROPIC_API_KEY", "SLACK_BOT_TOKEN", "NOTION_TOKEN")
KEYCHAIN_SERVICE = "dreamnote-agent"
CUTOFF_HOUR = 12  # 맥이 잠자기 등으로 늦게 깨어나 이 시각을 넘기면 그날 자동 브리핑은 건너뛴다
POST_AT = dt.time(9, 50)  # 자동 실행은 미리(launchd 09:44) 만들어 두고 이 시각에 게시한다
WEEKDAYS = "월화수목금토일"


@dataclass
class Day:
    now: dt.datetime
    since: dt.datetime  # 직전 평일 00:00 KST. 아젠다의 "어제" 범위는 since ~ now
    label: str          # "11/13(금)"
    state_dir: Path
    dry_run: bool = False  # True면 아젠다는 외부(노션 등)와 상태 파일에 쓰지 않는다


def make_day(state_dir, dry_run=False):
    now = dt.datetime.now(KST)
    prev = now.date() - dt.timedelta(days=1)
    while prev.weekday() >= 5:  # 월요일이면 금요일부터
        prev -= dt.timedelta(days=1)
    return Day(now, dt.datetime.combine(prev, dt.time(), KST), f"{now:%m/%d}({WEEKDAYS[now.weekday()]})",
               state_dir, dry_run)


def load_secrets():
    for name in SECRETS:
        if os.environ.get(name):
            continue
        result = subprocess.run(["security", "find-generic-password", "-s", KEYCHAIN_SERVICE, "-a", name, "-w"],
                                capture_output=True, text=True)
        if result.returncode == 0:
            os.environ[name] = result.stdout.strip()


def wait_for_network(limit=180):
    """잠자기에서 깨어난 직후엔 네트워크가 늦게 붙으므로, Slack에 닿을 때까지 최대 limit초 기다린다."""
    deadline = time.monotonic() + limit
    while True:
        try:
            urllib.request.urlopen("https://slack.com/api/api.test", timeout=10).close()
            return
        except OSError:
            if time.monotonic() > deadline:
                raise RuntimeError(f"{limit}초 동안 네트워크에 연결되지 않아 중단")
            time.sleep(10)


def run_agenda(name, day):
    """(모듈, 메시지 목록, 오류)를 돌려준다. 실패해도 다른 아젠다는 계속 돈다."""
    module = importlib.import_module(f"agendas.{name}")
    try:
        return module, module.run(day), None
    except Exception as e:
        traceback.print_exc()
        return module, [], e


def check():
    """토큰과 연결을 하나씩 확인해 출력한다. 토큰 값은 출력하지 않는다."""
    def get(url, headers):
        with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=15) as resp:
            return json.load(resp)

    checks = {
        "ANTHROPIC_API_KEY": lambda: get("https://api.anthropic.com/v1/models/claude-sonnet-5-5", {
            "x-api-key": os.environ["ANTHROPIC_API_KEY"], "anthropic-version": "2023-06-01"})["id"],
        "SLACK_BOT_TOKEN": lambda: (lambda d: d["user"] if d.get("ok") else f"실패 {d.get('error')}")(get(
            "https://slack.com/api/auth.test", {"Authorization": f"Bearer {os.environ['SLACK_BOT_TOKEN']}"})),
        "NOTION_TOKEN": lambda: get("https://api.notion.com/v1/users/me", {
            "Authorization": f"Bearer {os.environ['NOTION_TOKEN']}", "Notion-Version": "2022-06-28"})["name"],
    }
    for name, probe in checks.items():
        try:
            print(f"{name:18} {'OK ' + str(probe()) if os.environ.get(name) else '없음 → ops/set-secret.sh ' + name}")
        except Exception as e:
            print(f"{name:18} 실패: {e}")
    from agendas.servers import HOSTS
    for alias, host in HOSTS:
        r = subprocess.run(["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=8", host, "hostname"],
                           capture_output=True, text=True)
        print(f"SSH {alias:14} {'OK ' + r.stdout.strip() if r.returncode == 0 else '실패: ' + r.stderr.strip()[:200]}")


def main():
    parser = argparse.ArgumentParser(description="평일 아침 브리핑")
    parser.add_argument("agendas", nargs="*", help=f"실행할 아젠다 (기본 전체: {' '.join(AGENDAS)})")
    parser.add_argument("--dry-run", action="store_true", help="게시하지 않고 출력")
    parser.add_argument("--check", action="store_true", help="토큰·연결 확인")
    args = parser.parse_args()

    load_secrets()
    if args.check:
        check()
        return

    state_dir = Path(os.environ.get("BRIEFING_STATE_DIR")
                     or Path.home() / "Library/Application Support/dreamnote-agent")
    state_dir.mkdir(parents=True, exist_ok=True)
    day = make_day(state_dir, args.dry_run)
    done = state_dir / f"done-{day.now:%Y-%m-%d}"
    auto = not args.agendas
    if auto and not args.dry_run:
        if day.now.weekday() >= 5 or day.now.hour >= CUTOFF_HOUR or done.exists():
            print(f"{day.now:%F %T} 건너뜀 (주말·{CUTOFF_HOUR}시 이후·이미 보냄 중 하나)")
            return
    names = args.agendas or AGENDAS
    unknown = set(names) - set(AGENDAS)
    if unknown:
        sys.exit(f"없는 아젠다: {', '.join(unknown)} (가능: {', '.join(AGENDAS)})")

    wait_for_network()
    user = os.environ.get("BRIEFING_SLACK_USER") or "U0ACBQY56HY"
    os.environ.setdefault("SLACK_CHANNEL_ID", user)  # 봇에게 사용자 ID로 보내면 앱 DM으로 간다
    with ThreadPoolExecutor(max_workers=len(names)) as pool:
        results = list(pool.map(lambda n: run_agenda(n, day), names))

    post_at = dt.datetime.combine(day.now.date(), POST_AT, KST)
    wait = (post_at - dt.datetime.now(KST)).total_seconds()
    if auto and not args.dry_run and wait > 0:
        time.sleep(wait)

    failed = 0
    for module, messages, error in results:  # 아젠다 순서대로 게시
        if error:
            failed += 1
            messages = [f"⚠️ *{module.TITLE}* 보고를 만들지 못했어요: `{str(error)[:300]}`"]
        for text in messages:
            if args.dry_run:
                print(f"\n===== {module.TITLE} =====\n{text}")
            else:
                post_slack(text, "아침 브리핑", module.ICON, channel=user)
    if auto and not args.dry_run:
        done.touch()
    print(f"{dt.datetime.now(KST):%F %T} 완료: 아젠다 {len(results)}개, 실패 {failed}개")
    if failed:
        sys.exit(1)


if __name__ == "__main__":
    main()
