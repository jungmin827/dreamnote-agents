"""PR 위험도 판정 (섀도 모드): 결정적 규칙 + 모델 판정을 합쳐 low/medium/high 등급을 낸다.

규칙은 트루밸류 레포 구조(OnPremiseOSServer·App·Ops, DreamClassDemo, claude-skills)에 맞췄다.
규칙에 하나라도 걸리면 모델이 low라고 해도 low가 될 수 없다 (Meta RADAR·Anthropic 방식).
"""
import re

TIERS = ["low", "medium", "high"]
LABELS = {"low": "🟢 *위험도 낮음* · 자동 승인 후보", "medium": "🟡 *위험도 보통* · 리뷰 1명",
          "high": "🔴 *위험도 높음* · 리뷰 2명 권장"}

# 저위험으로 볼 수 있는 최대 규모. 처음엔 엄격하게 두고 기록을 보며 푼다.
LOW_MAX_LINES = 300
LOW_MAX_FILES = 15
LOW_MIN_CONFIDENCE = 8

# diff에서 빼고 모델에 넘길 파일 (변경 사실은 파일 목록에 남는다)
NOISE = re.compile(r"(^|/)(package-lock\.json|yarn\.lock|pnpm-lock\.yaml|gradlew(\.bat)?)$"
                   r"|^drizzle/meta/|\.snap$")

# (적용 레포 또는 None=전체, 경로 정규식, 등급, 사유)
PATH_RULES = [
    (None, r"^\.github/", "high", "CI·워크플로 변경"),
    (None, r"(^|/)(Dockerfile|docker-compose[^/]*\.ya?ml|daemon\.json)$|^docker/|^deploy/|\.service(\.in)?$"
           r"|nginx[^/]*\.conf$", "high", "배포·인프라 설정"),
    (None, r"^drizzle/|^src/db/|(^|/)drizzle\.config\.ts$", "high", "DB 스키마·마이그레이션"),
    (None, r"/config/security/|/auth/|(^|/)(TokenUtils|TokenDto|tokenStore|oauthClient|session)\.\w+$"
           r"|PasswordChangeRequiredFilter|passwordRules", "high", "인증·보안"),
    (None, r"(^|/)(package\.json|build\.gradle(\.kts)?|settings\.gradle(\.kts)?|gradle\.properties)$"
           r"|^gradle/wrapper/", "medium", "의존성·빌드 설정"),
    (None, r"(^|/)application[^/]*\.ya?ml$|(^|/)logback[^/]*\.xml$|(^|/)\.env"
           r"|(^|/)(next|vite)\.config\.\w+$|(^|/)instrumentation\.ts$", "medium", "실행 설정"),
    (None, r"(^|/)(prompt|prompts|llm)/", "medium", "AI 프롬프트·모델 호출"),
    ("OnPremiseOSServer", r"/audit_log/", "high", "개인정보 접속기록(감사 로그)"),
    ("OnPremiseOSServer", r"/system_update/|^update/|^monitoring/", "high", "납품 장비 원격 업데이트·모니터링"),
    ("OnPremiseOSServer", r"/member/", "medium", "회원·계정"),
    ("OnPremiseOSApp", r"^src/core/", "medium", "앱 공통 코어(네트워크·DI·내비게이션)"),
    ("OnPremiseOSOps", r"^(?!docs/|README\.md$)", "high", "납품 장비 설치·운영 스크립트"),
    ("DreamClassDemo", r"^scripts/", "high", "DB·배포 스크립트"),
]

# 변경된 줄(+/-)에서 찾는 패턴: (경로 정규식, 내용 정규식, 등급, 사유)
CONTENT_RULES = [
    # 서버는 스키마(DDL)와 프롬프트 같은 기본 데이터(INSERT/UPDATE)를 같은 docs/sql/*.sql에 둔다
    (r"\.sql$", r"(?i)^\s*(create|alter|drop|truncate)\s+(table|index|unique|type|sequence|view|schema)\b"
                r"|\badd\s+column\b"
                r"|^\s*`?\w+`?\s+((var)?char|(medium|long)?text|(big|small|tiny)?int(eger)?|timestamp|datetime"
                r"|date|boolean|bool|decimal|numeric|jsonb?|uuid|double|float|real|(big)?serial)\b",
     "high", "DB 스키마 변경"),
    (r"\.sql$", r"(?i)^\s*(insert|update|delete|merge)\b", "medium", "DB 기본 데이터 변경"),
    (r"\.java$", r"@(Entity|Table|Column|JoinColumn|OneToMany|ManyToOne|ManyToMany|OneToOne)\b",
     "high", "JPA 엔티티(DB 컬럼) 변경"),
    (r"(^|/)application[^/]*\.ya?ml$", r"(?i)^(?!\s*#).*(jwt|token|oauth|cors|security|password|session|secret)",
     "high", "인증·보안 설정"),
    (r"\.java$", r"@(PreAuthorize|Secured|RolesAllowed)\b|\.(permitAll|hasRole|hasAuthority|authenticated)\(",
     "high", "권한 검사 변경"),
    (r"\.java$", r"@Scheduled\b", "medium", "스케줄 작업"),
    (r"\.(ya?ml|properties|json|sh|conf)$|(^|/)\.env",
     r"(?i)(secret|password|passwd|api[_-]?key|private[_-]?key|token)\s*[:=]\s*['\"]?[^\s'\"$]{6,}",
     "high", "비밀값 노출 의심"),
]


def split_diff(diff):
    """unified diff를 [(path, text)]로 나눈다."""
    out = []
    for part in re.split(r"(?m)^(?=diff --git )", diff):
        m = re.match(r"diff --git a/\S+ b/(\S+)", part)
        if m:
            out.append((m.group(1), part))
    return out


def changed_lines(text):
    return [line[1:] for line in text.splitlines()
            if line[:1] in ("+", "-") and not line.startswith(("+++", "---"))]


def check_rules(repo, files, diff_parts, total_lines, file_count):
    """규칙에 걸린 [(등급, 사유)]를 사유 중복 없이 돌려준다."""
    name = repo.split("/")[-1]
    hits = {}

    def hit(tier, reason):
        if reason not in hits or TIERS.index(tier) > TIERS.index(hits[reason]):
            hits[reason] = tier

    for path in files:
        for repo_only, pattern, tier, reason in PATH_RULES:
            if repo_only in (None, name) and re.search(pattern, path):
                hit(tier, reason)
    for path, text in diff_parts:
        lines = changed_lines(text)
        for path_pattern, pattern, tier, reason in CONTENT_RULES:
            if re.search(path_pattern, path) and any(re.search(pattern, line) for line in lines):
                hit(tier, reason)
    if total_lines > LOW_MAX_LINES or file_count > LOW_MAX_FILES:
        hit("medium", f"대규모 변경({total_lines}줄·파일 {file_count}개)")
    return [(tier, reason) for reason, tier in hits.items()]


def decide(rule_hits, model, diff_truncated):
    """규칙과 모델 판정을 합쳐 (최종 등급, 사유 목록)을 낸다. 의심스러우면 위로 올린다."""
    rule_hits = sorted(rule_hits, key=lambda h: -TIERS.index(h[0]))
    tier = rule_hits[0][0] if rule_hits else "low"
    reasons = [reason for _, reason in rule_hits]

    model_tier = model.get("tier") if model.get("tier") in TIERS else "medium"
    if model_tier == "low" and any(s.get("signal") == "risk" for s in model.get("signals") or []):
        model_tier = "medium"
    if model_tier == "low" and int(model.get("confidence") or 0) < LOW_MIN_CONFIDENCE:
        model_tier = "medium"
        reasons.append("모델 판단 확신 부족")
    if model_tier != "low" and model.get("tier_reason"):
        reasons.append(model["tier_reason"])
    if TIERS.index(model_tier) > TIERS.index(tier):
        tier = model_tier
    if diff_truncated and tier == "low":
        tier = "medium"
        reasons.append("diff 일부만 확인")
    return tier, reasons
