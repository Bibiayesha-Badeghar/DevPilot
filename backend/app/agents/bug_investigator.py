"""Deterministic bug report parsing, candidate file ranking, workflow tracing, and hypothesis synthesis."""

import re
from dataclasses import dataclass, field
from pathlib import PurePosixPath
from typing import Any

from app.tools.base import ToolResult

_STOPWORDS: frozenset[str] = frozenset(
    {
        # Articles, pronouns, conjunctions, prepositions, auxiliaries
        "a",
        "about",
        "above",
        "across",
        "actual",
        "actually",
        "add",
        "after",
        "again",
        "against",
        "all",
        "almost",
        "also",
        "always",
        "an",
        "and",
        "another",
        "any",
        "are",
        "around",
        "as",
        "at",
        "be",
        "because",
        "been",
        "before",
        "being",
        "below",
        "between",
        "both",
        "but",
        "by",
        "can",
        "cannot",
        "could",
        "current",
        "currently",
        "did",
        "do",
        "does",
        "doing",
        "done",
        "during",
        "each",
        "either",
        "else",
        "every",
        "existing",
        "for",
        "from",
        "further",
        "get",
        "gets",
        "getting",
        "got",
        "had",
        "has",
        "have",
        "having",
        "here",
        "how",
        "however",
        "if",
        "in",
        "instead",
        "into",
        "is",
        "it",
        "its",
        "just",
        "latest",
        "make",
        "many",
        "may",
        "might",
        "modify",
        "modified",
        "modifying",
        "more",
        "most",
        "must",
        "necessary",
        "need",
        "needs",
        "neither",
        "never",
        "new",
        "no",
        "nor",
        "not",
        "now",
        "of",
        "off",
        "often",
        "on",
        "only",
        "or",
        "other",
        "our",
        "out",
        "over",
        "please",
        "plus",
        "preserve",
        "same",
        "seems",
        "several",
        "should",
        "since",
        "so",
        "some",
        "sometimes",
        "still",
        "stop",
        "such",
        "than",
        "that",
        "the",
        "their",
        "them",
        "then",
        "there",
        "these",
        "they",
        "this",
        "those",
        "through",
        "to",
        "too",
        "under",
        "unless",
        "until",
        "using",
        "very",
        "want",
        "was",
        "we",
        "were",
        "what",
        "when",
        "where",
        "whether",
        "which",
        "while",
        "who",
        "why",
        "will",
        "with",
        "within",
        "without",
        "would",
        "you",
        "your",
        # Instruction & prompt-framing verbs/nouns
        "actual",
        "actually",
        "analyze",
        "analyse",
        "appears",
        "application",
        "app",
        "based",
        "behavior",
        "behaviour",
        "broken",
        "bug",
        "bugs",
        "case",
        "cases",
        "cause",
        "caused",
        "causes",
        "certain",
        "check",
        "checking",
        "claim",
        "class",
        "code",
        "codebase",
        "complete",
        "completely",
        "completeness",
        "component",
        "components",
        "confirm",
        "connect",
        "correction",
        "debug",
        "debugging",
        "defect",
        "demonstrate",
        "demonstrated",
        "describe",
        "described",
        "description",
        "details",
        "determine",
        "different",
        "distinguish",
        "endpoint",
        "endpoints",
        "ensure",
        "error",
        "errors",
        "evaluate",
        "evaluated",
        "evaluating",
        "evaluation",
        "evidence",
        "examine",
        "expected",
        "explain",
        "fail",
        "failed",
        "failing",
        "fails",
        "failure",
        "feature",
        "file",
        "files",
        "find",
        "fix",
        "fixed",
        "fixing",
        "follow",
        "following",
        "function",
        "functions",
        "general",
        "given",
        "happen",
        "happening",
        "happens",
        "help",
        "high",
        "identify",
        "implementation",
        "implement",
        "incorporate",
        "incorporated",
        "incorporates",
        "incorrect",
        "incorrectly",
        "information",
        "input",
        "inputs",
        "inspect",
        "investigate",
        "investigating",
        "investigation",
        "issue",
        "issues",
        "item",
        "items",
        "justified",
        "larger",
        "layer",
        "likely",
        "line",
        "lines",
        "locate",
        "look",
        "looking",
        "looks",
        "low",
        "meaningful",
        "mentioned",
        "method",
        "methods",
        "module",
        "modules",
        "output",
        "outputs",
        "package",
        "persist",
        "persisted",
        "possibly",
        "possible",
        "probably",
        "problem",
        "problems",
        "produced",
        "progress",
        "project",
        "provided",
        "reads",
        "relevant",
        "report",
        "reported",
        "repo",
        "repository",
        "reproduce",
        "resolve",
        "result",
        "results",
        "return",
        "returned",
        "returning",
        "returns",
        "review",
        "root",
        "run",
        "running",
        "runs",
        "script",
        "see",
        "showing",
        "shows",
        "smaller",
        "something",
        "source",
        "specific",
        "stage",
        "stages",
        "step",
        "steps",
        "submission",
        "submit",
        "submitted",
        "summarize",
        "supports",
        "symptom",
        "symptoms",
        "system",
        "targeted",
        "thing",
        "things",
        "trace",
        "understand",
        "unexpected",
        "unexpectedly",
        "value",
        "values",
        "verified",
        "verify",
        "verifying",
        "work",
        "working",
        "works",
        "workflow",
        "workflows",
        "wrong",
    }
)

_FRAMEWORK_TERMS: frozenset[str] = frozenset(
    {
        "flask",
        "fastapi",
        "react",
        "typescript",
        "javascript",
        "python",
        "sqlite",
        "sqlalchemy",
        "pydantic",
        "json",
        "html",
        "css",
        "http",
        "https",
        "rest",
        "ajax",
        "fetch",
        "axios",
        "pytest",
        "vite",
    }
)

_CONCEPT_SYNONYMS: dict[str, tuple[str, ...]] = {
    "discount": ("discount", "coupon", "promo", "apply_percentage_discount", "pricing"),
    "coupon": ("coupon", "discount", "promo", "pricing"),
    "promo": ("promo", "discount", "coupon"),
    "checkout": ("checkout", "order", "total", "calculate_order_total", "cart"),
    "price": ("price", "pricing", "total", "subtotal", "amount", "tax"),
    "total": ("total", "subtotal", "calculate", "amount"),
    "tax": ("tax", "tax_rate", "total"),
    "cart": ("cart", "order", "checkout", "item"),
    "feedback": ("feedback", "save_feedback", "user_feedback", "/feedback"),
    "retrain": ("retrain", "train_model", "train", "fit"),
    "train": ("train", "train_model", "fit"),
    "prediction": ("predict", "predict_spam", "classify", "model"),
    "predict": ("predict", "predict_spam", "classify", "load_model"),
    "auth": ("auth", "login", "token", "session", "authorize", "verify"),
    "login": ("login", "auth", "session", "password", "token"),
    "token": ("token", "auth", "jwt", "session"),
    "save": ("save", "persist", "store", "insert", "commit", "write"),
    "profile": ("profile", "user", "account", "update"),
    "upload": ("upload", "file", "save"),
    "email": ("email", "message", "mail", "validate_email"),
    "spam": ("spam", "classify", "predict", "vectorizer"),
    "webhook": ("webhook", "billing", "charge", "event", "signature"),
    "billing": ("billing", "charge", "invoice", "payment", "refund"),
    "refund": ("refund", "billing", "payment", "credit"),
}

_IDENTIFIER_RE = re.compile(r"\b[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*\b")
_BACKTICK_RE = re.compile(r"`([^`\n]{2,80})`")
_ROUTE_RE = re.compile(r"(?<![A-Za-z0-9_.:])(/[A-Za-z0-9_/\-]{2,60})")
_FILENAME_EXTS: tuple[str, ...] = (
    ".py",
    ".html",
    ".htm",
    ".css",
    ".js",
    ".ts",
    ".tsx",
    ".jsx",
    ".json",
    ".yaml",
    ".yml",
    ".toml",
    ".pkl",
    ".joblib",
    ".db",
    ".sqlite",
    ".csv",
    ".sql",
)
_EXCEPTION_RE = re.compile(r"\b[A-Z][A-Za-z0-9]*(?:Error|Exception|Warning)\b")
_QUOTED_ERROR_RE = re.compile(r"""(?:raises?|throws?|error[:\s]+)\s*['"]([^'"]{3,120})['"]""", re.IGNORECASE)

_IMPLEMENTATION_EXTS: frozenset[str] = frozenset(
    {".py", ".pyi", ".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".go", ".rs", ".java", ".rb", ".php"}
)
_TEMPLATE_OR_ASSET_EXTS: frozenset[str] = frozenset({".html", ".htm", ".css", ".scss", ".sass", ".svg"})
_DOC_EXTS: frozenset[str] = frozenset({".md", ".mdx", ".rst", ".txt"})
_CONFIG_EXTS: frozenset[str] = frozenset({".json", ".yml", ".yaml", ".toml", ".ini", ".cfg"})

_MODEL_ARTIFACT_EXTS: tuple[str, ...] = (
    ".pkl",
    ".pickle",
    ".joblib",
    ".h5",
    ".pt",
    ".onnx",
    ".model",
)
_DATA_STORE_EXTS: tuple[str, ...] = (".db", ".sqlite", ".sqlite3", ".csv", ".json")


_FILE_PATH_RE = re.compile(
    r"(?<![A-Za-z0-9_])([A-Za-z0-9_.\-/\\]+(?:\.(?:py|html|htm|css|js|ts|tsx|jsx|json|yaml|yml|toml|sql)))\b"
)
_QUOTED_LABEL_RE = re.compile(r"""['"]([A-Za-z0-9 _/\-]{2,48})['"]""")


@dataclass
class ParsedBugReport:
    """Structured extraction from a natural-language bug report."""

    title: str
    keywords: list[str]
    identifiers: list[str]
    filenames: list[str] = field(default_factory=list)
    routes: list[str] = field(default_factory=list)
    error_messages: list[str] = field(default_factory=list)
    symptoms: list[str] = field(default_factory=list)
    domain_terms: list[str] = field(default_factory=list)
    expected_behavior: str | None = None
    actual_behavior: str | None = None
    ui_elements: list[str] = field(default_factory=list)
    user_actions: list[str] = field(default_factory=list)
    trigger_conditions: list[str] = field(default_factory=list)
    negative_constraints: list[str] = field(default_factory=list)
    architectural_layers: list[str] = field(default_factory=list)
    framework_terms: list[str] = field(default_factory=list)
    concept_synonyms: list[str] = field(default_factory=list)


@dataclass
class RankedCandidate:
    """Candidate source file scored by multi-signal observed evidence and file role."""

    file_path: str
    score: float
    file_role: str = "implementation"
    architectural_role: str = "implementation"
    selection_reason: str = ""
    matched_keywords: list[str] = field(default_factory=list)
    matched_lines: list[int] = field(default_factory=list)
    signals: dict[str, Any] = field(default_factory=dict)


@dataclass
class WorkflowTrace:
    """Cross-file AST call, import, inheritance, frontend, and epistemic workflow summary."""

    imports: list[str] = field(default_factory=list)
    unused_imports: list[str] = field(default_factory=list)
    direct_calls: list[str] = field(default_factory=list)
    method_calls: list[str] = field(default_factory=list)
    class_inheritance: list[str] = field(default_factory=list)
    inferred_relationships: list[str] = field(default_factory=list)
    structured_relationships: list[dict[str, Any]] = field(default_factory=list)
    workflow_roles: dict[str, list[str]] = field(default_factory=dict)
    artifact_literals_by_file: dict[str, list[str]] = field(default_factory=dict)
    silent_excepts: list[str] = field(default_factory=list)
    unverified_assumptions: list[str] = field(default_factory=list)
    workflow_map: dict[str, Any] = field(default_factory=dict)


@dataclass
class CoverageAudit:
    """Coverage evaluation after initial inspection determining whether recovery is needed."""

    needs_recovery: bool = False
    uninspected_candidates: list[str] = field(default_factory=list)
    unsearched_terms: list[str] = field(default_factory=list)
    missing_layers: list[str] = field(default_factory=list)
    unresolved_relationships: list[str] = field(default_factory=list)
    parsing_failures: list[str] = field(default_factory=list)
    skipped_items: list[str] = field(default_factory=list)
    limits_reached: list[str] = field(default_factory=list)


@dataclass
class HypothesisSynthesis:
    """Epistemic synthesis distinguishing confirmed facts, hypothesis, contradictions, and gaps."""

    confirmed_facts: list[str]
    hypothesis: str | None
    confidence_level: str
    confidence_explanation: str
    missing_information: list[str]
    outcome_status: str = "insufficient_evidence"
    supporting_evidence: list[str] = field(default_factory=list)
    contradicting_evidence: list[str] = field(default_factory=list)
    suggested_next_step: str = "Execute repository tests to verify or refute behavior."


def _derive_title(bug_report: str, explicit_title: str | None) -> str:
    """Create a concise title from explicit input or first sentence of bug report."""
    if explicit_title and explicit_title.strip():
        return explicit_title.strip()[:200]
    first_line = bug_report.strip().splitlines()[0].strip()
    if len(first_line) <= 100:
        return first_line
    return f"{first_line[:97]}..."


def _extract_expected_behavior(bug_report: str, explicit_expected: str | None) -> str | None:
    """Use user-provided expected behavior or extract an 'Expected ...' clause."""
    if explicit_expected and explicit_expected.strip():
        return explicit_expected.strip()
    match = re.search(
        r"(?i)\b(?:expected|should(?:\s+be|\s+return|\s+classify|\s+save|\s+load|\s+incorporate)?)\b[^.\n]*\.?",
        bug_report,
    )
    if match:
        return match.group(0).strip()
    return None


def _extract_symptoms(bug_report: str) -> list[str]:
    """Extract short clauses describing concrete observed failures or misbehaviors."""
    symptoms: list[str] = []
    for sentence in re.split(r"[.\n]+", bug_report):
        cleaned = sentence.strip()
        if not cleaned:
            continue
        if re.search(
            r"(?i)\b(returns?|raises?|throws?|fails?|crashes?|always|never|instead|wrong|incorrect|missing|empty|ignores?|not\s+used|500|404)\b",
            cleaned,
        ):
            symptoms.append(cleaned[:220])
    return symptoms[:4]


def _is_technical_identifier(token: str) -> bool:
    """Determine whether a token looks like a code symbol, filename, or exception."""
    if token.lower() in _STOPWORDS or token.lower() in _FRAMEWORK_TERMS:
        return False
    if "_" in token:
        return True
    if "." in token and not token.endswith("."):
        return True
    upper_count = sum(1 for c in token if c.isupper())
    lower_count = sum(1 for c in token if c.islower())
    if upper_count >= 2 and lower_count >= 1:
        return True
    return False


def _extract_actual_behavior(bug_report: str) -> str | None:
    """Extract observed/actual behavior contrast clause if present."""
    patterns = (
        r"(?i)\b(?:actually|instead(?:\s+of\b[^.,;\n]*)?|currently)\b[^.\n]{4,160}\.?",
        r"(?i)\b(?:returns?|charges?|saves?|displays?|raises?|throws?|produces?)\b[^.\n]{3,140}\.?",
    )
    for pat in patterns:
        match = re.search(pat, bug_report)
        if match:
            return match.group(0).strip()
    return None


def _extract_ui_elements(bug_report: str) -> list[str]:
    """Extract referenced UI components, interactive elements, and quoted labels."""
    elements: list[str] = []
    seen: set[str] = set()
    for match in re.finditer(
        r"(?i)\b([A-Za-z][A-Za-z0-9_\- ]{1,30}\s+(?:button|form|modal|tab|input|field|checkbox|dropdown|dialog|panel|page))\b",
        bug_report,
    ):
        val = match.group(1).strip()
        if val.lower() not in seen:
            seen.add(val.lower())
            elements.append(val)
    for quoted in _QUOTED_LABEL_RE.findall(bug_report):
        cleaned = quoted.strip()
        if cleaned and cleaned.lower() not in _STOPWORDS and cleaned.lower() not in seen:
            seen.add(cleaned.lower())
            elements.append(cleaned)
    return elements[:6]


def _extract_user_actions(bug_report: str) -> list[str]:
    """Extract concrete user verbs describing interactions."""
    actions: list[str] = []
    seen: set[str] = set()
    for word in re.findall(
        r"(?i)\b(submitting|submit|clicking|click|saving|save|uploading|upload|checkout|login|logging|filtering|searching|applying|apply|deleting|updating|retraining|retrain)\b",
        bug_report,
    ):
        norm = word.lower()
        if norm not in seen:
            seen.add(norm)
            actions.append(norm)
    return actions[:6]


def _extract_triggers_and_negations(bug_report: str) -> tuple[list[str], list[str]]:
    """Extract conditional triggers and negative constraints from natural-language prose."""
    triggers: list[str] = []
    negatives: list[str] = []
    for sentence in re.split(r"[.\n]+", bug_report):
        cleaned = sentence.strip()
        if not cleaned:
            continue
        trig = re.search(r"(?i)\b(?:when|after|before|if|whenever|upon)\b[^,;\n]{4,140}", cleaned)
        if trig and len(triggers) < 4:
            triggers.append(trig.group(0).strip())
        neg = re.search(
            r"(?i)\b(?:without|never|does\s+not|doesn't|do\s+not|don't|cannot|can't|fails?\s+to|not\s+updating|not\s+saved)\b[^,;\n]{0,120}",
            cleaned,
        )
        if neg and len(negatives) < 4:
            negatives.append(neg.group(0).strip())
    return triggers, negatives


def _infer_architectural_layers(
    bug_report: str,
    *,
    routes: list[str],
    ui_elements: list[str],
    filenames: list[str],
) -> list[str]:
    """Infer plausible architectural layers mentioned by report signals (as candidate hints only)."""
    lowered = bug_report.lower()
    layers: list[str] = []
    if ui_elements or any(
        tok in lowered
        for tok in ("ui", "button", "form", "modal", "page", "component", "react", "html", ".tsx", ".jsx", ".html")
    ):
        layers.append("frontend_ui")
    if routes or any(tok in lowered for tok in ("api", "endpoint", "request", "fetch", "route", "post", "get", "http")):
        layers.append("backend_route")
    if any(tok in lowered for tok in ("service", "calculate", "pricing", "discount", "billing", "processor", "logic")):
        layers.append("service")
    if any(tok in lowered for tok in ("database", "db", "sqlite", "sql", "save", "store", "persist", "feedback", "table")):
        layers.append("persistence")
    if any(tok in lowered for tok in ("train", "retrain", "model", "predict", "vectorizer", ".pkl", ".joblib")):
        layers.append("ml_pipeline")
    if any(tok in lowered for tok in ("config", "setting", "env", "timeout", "threshold")):
        layers.append("config")
    if any(tok in lowered for tok in ("job", "worker", "queue", "cron", "background")):
        layers.append("background_job")
    if any(".py" in fn.lower() and "test_" in fn.lower() for fn in filenames) or "test" in lowered:
        layers.append("tests")
    return layers


def _expand_concept_synonyms(domain_terms: list[str], user_actions: list[str]) -> list[str]:
    """Project natural-language concepts to common implementation identifier stems without inventing facts."""
    synonyms: list[str] = []
    seen: set[str] = {t.lower() for t in domain_terms}
    for term in [*domain_terms, *user_actions]:
        stem = term.lower().rstrip("s")
        for key in (term.lower(), stem):
            for candidate in _CONCEPT_SYNONYMS.get(key, ()):
                c_low = candidate.lower()
                if c_low not in seen and c_low not in _STOPWORDS:
                    seen.add(c_low)
                    synonyms.append(candidate)
    return synonyms[:8]


def parse_bug_report(
    bug_report: str,
    title: str | None = None,
    expected_behavior: str | None = None,
) -> ParsedBugReport:
    """Extract technical identifiers, filenames, routes, errors, symptoms, UI hints, and domain terms."""
    identifiers: list[str] = []
    filenames: list[str] = []
    routes: list[str] = []
    error_messages: list[str] = []
    domain_terms: list[str] = []
    framework_terms: list[str] = []
    seen: set[str] = set()

    def _add_unique(target: list[str], value: str) -> None:
        key = value.lower()
        if key and key not in seen:
            seen.add(key)
            target.append(value)

    # 1. Explicit relative file paths (including directories like src/billing/tax.py)
    for rel_path in _FILE_PATH_RE.findall(bug_report):
        cleaned_fp = rel_path.strip().replace("\\", "/")
        if cleaned_fp and any(cleaned_fp.lower().endswith(ext) for ext in _FILENAME_EXTS):
            _add_unique(filenames, cleaned_fp)
            base_tok = PurePosixPath(cleaned_fp).name
            if base_tok.lower() not in seen:
                _add_unique(identifiers, base_tok)

    # 2. Backticked explicit code symbols / filenames / routes
    for quoted in _BACKTICK_RE.findall(bug_report):
        token = quoted.strip()
        if not token or " " in token:
            continue
        if token.startswith("/"):
            _add_unique(routes, token)
        elif any(token.lower().endswith(ext) for ext in _FILENAME_EXTS):
            _add_unique(filenames, token.replace("\\", "/"))
            _add_unique(identifiers, token)
        elif token.lower() not in _STOPWORDS:
            _add_unique(identifiers, token)

    # 3. Exception class names & quoted error strings
    for exc_name in _EXCEPTION_RE.findall(bug_report):
        _add_unique(error_messages, exc_name)
        _add_unique(identifiers, exc_name)

    for err_str in _QUOTED_ERROR_RE.findall(bug_report):
        cleaned_err = err_str.strip()
        if cleaned_err and cleaned_err.lower() not in seen:
            error_messages.append(cleaned_err)
            seen.add(cleaned_err.lower())

    # 4. URL routes like /predict or /feedback or /api/orders
    for route in _ROUTE_RE.findall(bug_report):
        if any(route.lower().endswith(ext) for ext in _FILENAME_EXTS):
            continue
        if "/" in route[1:] and any(route.lower().startswith(f"/{fn.split('/')[0].lower()}/") for fn in filenames):
            continue
        _add_unique(routes, route)

    # 5. Snake_case, camelCase, dotted attributes, and filenames in prose
    for token in _IDENTIFIER_RE.findall(bug_report):
        lowered = token.lower()
        if any(lowered.endswith(ext) for ext in _FILENAME_EXTS):
            _add_unique(filenames, token)
            _add_unique(identifiers, token)
            continue
        if _is_technical_identifier(token):
            _add_unique(identifiers, token)

    # 6. Meaningful domain terms vs framework terms (filtering instruction words)
    for raw_word in re.findall(r"[A-Za-z][A-Za-z0-9_]{2,}", bug_report):
        lowered = raw_word.lower()
        if lowered in _STOPWORDS or lowered in seen:
            continue
        if lowered in _FRAMEWORK_TERMS:
            seen.add(lowered)
            framework_terms.append(raw_word)
            continue
        seen.add(lowered)
        domain_terms.append(raw_word)

    ui_elements = _extract_ui_elements(bug_report)
    user_actions = _extract_user_actions(bug_report)
    triggers, negatives = _extract_triggers_and_negations(bug_report)
    arch_layers = _infer_architectural_layers(
        bug_report,
        routes=routes,
        ui_elements=ui_elements,
        filenames=filenames,
    )
    concept_synonyms = _expand_concept_synonyms(domain_terms, user_actions)

    prioritized_keywords: list[str] = []
    kw_seen: set[str] = set()
    for group in (identifiers, filenames, routes, domain_terms, concept_synonyms):
        for item in group:
            item_key = item.lower()
            if item_key not in kw_seen and item_key not in _STOPWORDS:
                kw_seen.add(item_key)
                prioritized_keywords.append(item)

    return ParsedBugReport(
        title=_derive_title(bug_report, title),
        keywords=prioritized_keywords[:10],
        identifiers=identifiers[:8],
        filenames=filenames[:6],
        routes=routes[:4],
        error_messages=error_messages[:4],
        symptoms=_extract_symptoms(bug_report),
        domain_terms=domain_terms[:8],
        expected_behavior=_extract_expected_behavior(bug_report, expected_behavior),
        actual_behavior=_extract_actual_behavior(bug_report),
        ui_elements=ui_elements,
        user_actions=user_actions,
        trigger_conditions=triggers,
        negative_constraints=negatives,
        architectural_layers=arch_layers,
        framework_terms=framework_terms[:6],
        concept_synonyms=concept_synonyms,
    )


def _is_test_path(rel_path: str) -> bool:
    parts = rel_path.lower().split("/")
    filename = parts[-1]
    return (
        "tests" in parts
        or "test" in parts
        or filename.startswith("test_")
        or filename.endswith("_test.py")
        or ".test." in filename
        or ".spec." in filename
    )


def classify_file_role(rel_path: str) -> str:
    """Classify a file path into coarse role: implementation, test, template_or_asset, documentation, config, or other."""
    if _is_test_path(rel_path):
        return "test"
    lowered = rel_path.lower()
    parts = lowered.split("/")
    suffix = PurePosixPath(lowered).suffix
    if suffix in _TEMPLATE_OR_ASSET_EXTS or "templates" in parts or "static" in parts:
        return "template_or_asset"
    if suffix in _DOC_EXTS:
        return "documentation"
    if suffix in _CONFIG_EXTS:
        return "config"
    if suffix in _IMPLEMENTATION_EXTS:
        return "implementation"
    return "other"


def classify_architectural_file_role(rel_path: str) -> str:
    """Classify a file into fine-grained architectural role without hiding coarse roles."""
    coarse = classify_file_role(rel_path)
    if coarse == "test":
        return "test"
    if coarse == "documentation":
        return "documentation"
    lowered = rel_path.lower()
    parts = set(lowered.split("/"))
    suffix = PurePosixPath(lowered).suffix
    stem = PurePosixPath(lowered).stem

    if suffix in (".tsx", ".jsx") or "components" in parts or "pages" in parts or "features" in parts:
        return "ui_component"
    if "templates" in parts or suffix in (".html", ".htm", ".css", ".scss"):
        return "template"
    if ("api" in stem or "client" in stem or "http" in stem) and suffix in (".ts", ".js", ".tsx", ".jsx"):
        return "api_client"
    if "routes" in parts or "api" in parts or "controllers" in parts or stem in ("app", "routes", "views", "controllers"):
        return "backend_route"
    if "services" in parts or "service" in stem or "engine" in stem or "processor" in stem or "calculator" in stem:
        return "service"
    if "models" in parts or "schemas" in parts or "entities" in parts:
        return "database_model"
    if any(tok in lowered for tok in ("persist", "store", "repository", "db", "dao", "feedback_store")):
        return "persistence"
    if any(tok in lowered for tok in ("worker", "jobs", "tasks", "queue", "scheduler", "cron")):
        return "background_job"
    if coarse == "config" or any(tok in stem for tok in ("config", "settings", "constants")):
        return "config"
    if any(tok in lowered for tok in ("utils", "helpers", "common", "shared")):
        return "shared_utility"
    return "implementation"


def rank_candidate_files(
    search_results: list[ToolResult],
    source_files: list[str],
    identifiers: list[str],
    parsed: ParsedBugReport | None = None,
    test_files: list[str] | None = None,
) -> list[RankedCandidate]:
    """Rank repository files using multiple independent signals with transparent explanations."""
    scores: dict[str, float] = {}
    matched_kws: dict[str, set[str]] = {}
    matched_lines: dict[str, set[int]] = {}
    signals_by_file: dict[str, dict[str, Any]] = {}

    def _sig(fp: str) -> dict[str, Any]:
        return signals_by_file.setdefault(
            fp,
            {
                "exact_path_match": False,
                "definition_hits": 0,
                "route_hits": 0,
                "persistence_hits": 0,
                "api_client_hits": 0,
                "assertion_hits": 0,
                "identifier_match_count": 0,
                "concept_diversity": 0,
            },
        )

    ident_set = {item.lower() for item in identifiers}
    explicit_paths_norm = [fn.strip().replace("\\", "/").lower() for fn in (parsed.filenames if parsed else [])]
    explicit_basenames = {PurePosixPath(fn).name for fn in explicit_paths_norm}
    explicit_routes = {rt.lower() for rt in (parsed.routes if parsed else [])}
    error_set = {err.lower() for err in (parsed.error_messages if parsed else [])}
    ui_hints = {el.lower() for el in (parsed.ui_elements if parsed else [])}
    arch_layers = set(parsed.architectural_layers if parsed else [])
    ui_bug_hint = bool(
        "frontend_ui" in arch_layers
        or (
            parsed
            and any(
                ext in fn.lower()
                for fn in parsed.filenames
                for ext in (".html", ".css", ".js", ".tsx", ".jsx")
            )
        )
    )

    role_multipliers = {
        "implementation": 1.30,
        "test": 0.82,
        "config": 0.45,
        "template_or_asset": 0.90 if ui_bug_hint else 0.20,
        "documentation": 0.12,
        "other": 0.35,
    }

    # Signal 1: Exact file path / explicit filename match against repository inventory
    inventory = list(dict.fromkeys(list(source_files) + list(test_files or [])))
    for fp in inventory:
        fp_lower = fp.lower()
        fp_base = PurePosixPath(fp_lower).name
        for exp in explicit_paths_norm:
            if not exp:
                continue
            if fp_lower == exp or ("/" in exp and fp_lower.endswith(f"/{exp}")):
                scores[fp] = scores.get(fp, 0.0) + 6.5
                _sig(fp)["exact_path_match"] = True
                matched_kws.setdefault(fp, set()).add(exp)
                break
            elif fp_base == PurePosixPath(exp).name and exp in explicit_basenames:
                scores[fp] = scores.get(fp, 0.0) + 3.2
                _sig(fp)["exact_path_match"] = True
                matched_kws.setdefault(fp, set()).add(exp)
                break

    # Signal 2: Multi-signal search hit evaluation
    for result in search_results:
        query = str(result.data.get("query", ""))
        query_lower = query.lower()
        is_ident = query_lower in ident_set
        is_route = query_lower in explicit_routes
        is_error = query_lower in error_set
        is_ui = query_lower in ui_hints
        matches = result.data.get("matches", [])
        if not isinstance(matches, list):
            continue

        per_file_hits: dict[str, int] = {}

        for match in matches:
            file_path = str(match.get("file_path", ""))
            if not file_path:
                continue
            hit_count = per_file_hits.get(file_path, 0) + 1
            per_file_hits[file_path] = hit_count
            if hit_count > 3:
                continue

            role = classify_file_role(file_path)
            arch_role = classify_architectural_file_role(file_path)
            multiplier = role_multipliers.get(role, 0.5)
            base_weight = 4.5 if (is_ident or is_route or is_error) else (2.4 if is_ui else 1.2)
            if hit_count > 1:
                base_weight *= 0.40

            line_text = str(match.get("line_text", ""))
            stripped = line_text.lstrip()
            lower_line = line_text.lower()
            sig = _sig(file_path)

            if role == "implementation" and (
                stripped.startswith(("def ", "async def ", "class ", "export function ", "export async function ", "function "))
            ):
                base_weight += 2.2
                sig["definition_hits"] += 1
            elif stripped.startswith("@") and any(rt in lower_line for rt in ("route", ".get", ".post", ".put", ".delete")):
                base_weight += 1.8
                sig["route_hits"] += 1
            elif any(tok in lower_line for tok in ("fetch(", "axios.", "request(", "/api/")):
                base_weight += 1.2
                sig["api_client_hits"] += 1
            elif any(tok in lower_line for tok in ("sqlite", "cursor", "execute(", "commit(", "insert ", "select ", "json.dump")):
                base_weight += 1.2
                sig["persistence_hits"] += 1
            elif role == "test" and "assert" in lower_line:
                base_weight += 0.8
                sig["assertion_hits"] += 1

            # Architectural layer alignment bonus (kept smaller than direct implementation evidence)
            if (arch_role in ("ui_component", "api_client") and "frontend_ui" in arch_layers) or (
                arch_role in ("backend_route", "service", "persistence", "database_model")
                and arch_layers & {"backend_route", "service", "persistence"}
            ):
                base_weight += 0.5

            scores[file_path] = scores.get(file_path, 0.0) + (base_weight * multiplier)
            matched_kws.setdefault(file_path, set()).add(query)
            line_no = int(match.get("line_number", 0))
            if line_no > 0:
                matched_lines.setdefault(file_path, set()).add(line_no)

    # Signal 3: Diversity of distinct concepts/identifiers & transparent reason synthesis
    for file_path in scores:
        role = classify_file_role(file_path)
        arch_role = classify_architectural_file_role(file_path)
        basename = PurePosixPath(file_path.lower()).stem
        kws = matched_kws.get(file_path, set())
        sig = _sig(file_path)
        reasons: list[str] = []

        sig["concept_diversity"] = len(kws)
        if len(kws) >= 2 and role in ("implementation", "test"):
            scores[file_path] += min(3.0, 0.9 * (len(kws) - 1))

        # Only tiny tiebreaker when basename happens to share a keyword without stronger implementation evidence
        if any(kw.lower().replace(".py", "") == basename for kw in kws) and role in ("implementation", "test"):
            scores[file_path] += 0.4

        ident_hits = sorted(kw for kw in kws if kw.lower() in ident_set)
        route_hits = sorted(kw for kw in kws if kw.lower() in explicit_routes)
        domain_hits = sorted(
            kw for kw in kws if kw.lower() not in ident_set and kw.lower() not in explicit_routes
        )
        sig["identifier_match_count"] = len(ident_hits)

        if sig["exact_path_match"]:
            reasons.append("explicit file path referenced in report")
        if sig["definition_hits"]:
            reasons.append(f"{sig['definition_hits']} function/class definition match(es)")
        if ident_hits:
            reasons.append(f"matched identifier(s) {', '.join(ident_hits)}")
        if route_hits or sig["route_hits"]:
            reasons.append(f"route signal ({', '.join(route_hits) or 'decorator'})")
        if sig["api_client_hits"]:
            reasons.append("API request client call")
        if sig["persistence_hits"]:
            reasons.append("database/file persistence operation")
        if domain_hits:
            reasons.append(f"matched domain/concept term(s) {', '.join(domain_hits)}")

        role_label = {
            "implementation": f"Implementation ({arch_role})",
            "test": "Test file",
            "template_or_asset": f"Template/static asset ({arch_role}, lower priority)",
            "documentation": "Documentation file (lower priority)",
            "config": "Configuration file",
        }.get(role, "Repository file")

        lines_preview = sorted(matched_lines.get(file_path, set()))[:5]
        reason_str = (
            f"{role_label}: {'; '.join(reasons) or 'keyword match'}"
            + (f" at line(s) {lines_preview}" if lines_preview else "")
        )
        signals_by_file[file_path]["selection_reason"] = reason_str

    role_priority = {
        "implementation": 0,
        "test": 1,
        "config": 2,
        "other": 3,
        "template_or_asset": 4,
        "documentation": 5,
    }
    ranked = [
        RankedCandidate(
            file_path=fp,
            score=round(score, 2),
            file_role=classify_file_role(fp),
            architectural_role=classify_architectural_file_role(fp),
            selection_reason=str(signals_by_file[fp].get("selection_reason", "")),
            matched_keywords=sorted(matched_kws.get(fp, set())),
            matched_lines=sorted(matched_lines.get(fp, set())),
            signals={k: v for k, v in signals_by_file[fp].items() if k != "selection_reason"},
        )
        for fp, score in scores.items()
    ]
    ranked.sort(
        key=lambda item: (-item.score, role_priority.get(item.file_role, 9), item.file_path)
    )
    return ranked


def _resolve_relative_js_import(importer_path: str, module_spec: str, candidate_files: list[str]) -> str | None:
    """Resolve relative ES/TS module import (e.g. '../services/api') against repository files."""
    if not module_spec.startswith("."):
        return None
    base_parts = list(PurePosixPath(importer_path).parent.parts)
    for part in module_spec.split("/"):
        if part in ("", "."):
            continue
        if part == "..":
            if base_parts:
                base_parts.pop()
        else:
            base_parts.append(part)
    joined = "/".join(base_parts)
    ext_candidates = [joined] + [f"{joined}{ext}" for ext in (".ts", ".tsx", ".js", ".jsx", "/index.ts", "/index.tsx", "/index.js")]
    cand_set = set(candidate_files)
    for option in ext_candidates:
        if option in cand_set:
            return option
    return None


def find_connected_files(
    inspections: list[ToolResult],
    all_repo_files: list[str],
    already_inspected: set[str],
    max_additional: int = 6,
) -> list[tuple[str, str]]:
    """Follow Python/JS imports, UI->API routes, workflow stages, and related test files."""
    remaining_files = [fp for fp in all_repo_files if fp not in already_inspected]
    if not remaining_files:
        return []

    py_files = [fp for fp in remaining_files if fp.endswith(".py")]
    asset_files = [fp for fp in remaining_files if fp.endswith((".html", ".htm", ".js", ".ts", ".jsx", ".tsx"))]

    module_to_file: dict[str, str] = {}
    stem_to_files: dict[str, list[str]] = {}
    for fp in py_files:
        dotted = fp[:-3].replace("/", ".")
        module_to_file[dotted] = fp
        if dotted.startswith("src."):
            module_to_file[dotted[4:]] = fp
        if dotted.endswith(".__init__"):
            module_to_file[dotted[:-9]] = fp
        stem = PurePosixPath(fp).stem
        stem_to_files.setdefault(stem, []).append(fp)

    connected: list[tuple[str, str]] = []
    seen_targets: set[str] = set()
    inspected_stems = {
        PurePosixPath(fp).stem.lower()
        for fp in already_inspected
        if not _is_test_path(fp)
    }

    def _add_target(path: str, reason: str) -> bool:
        if path in seen_targets or path in already_inspected:
            return False
        seen_targets.add(path)
        connected.append((path, reason))
        return len(connected) >= max_additional

    # 1. Direct Python & JS/TS imports and referenced HTML templates / scripts
    for insp in inspections:
        if not insp.success or not insp.file_path:
            continue
        ast_data = insp.data.get("ast", {})
        if isinstance(ast_data, dict) and ast_data.get("parsed"):
            for imp in ast_data.get("imports", []):
                mod = str(imp.get("module") or "").strip()
                level = int(imp.get("level") or 0)
                if not mod and not level:
                    continue
                target = None
                if level > 0:
                    parent = PurePosixPath(insp.file_path).parent
                    for _ in range(level - 1):
                        parent = parent.parent
                    rel_mod = (str(parent / mod.replace(".", "/")) if mod else str(parent)).lstrip("./")
                    cand_py = f"{rel_mod}.py"
                    if cand_py in py_files:
                        target = cand_py
                if not target and mod:
                    target = module_to_file.get(mod)
                if not target and mod:
                    last_part = mod.split(".")[-1]
                    candidates = stem_to_files.get(last_part, [])
                    if len(candidates) == 1:
                        target = candidates[0]
                used_note = "" if imp.get("used_in_file", True) else " [imported symbol unused]"
                if target and _add_target(target, f"Imported by {insp.file_path} (`{mod}`){used_note}"):
                    return connected

            for tmpl in ast_data.get("referenced_templates", []):
                tmpl_name = PurePosixPath(str(tmpl).lower()).name
                for asset in asset_files:
                    if PurePosixPath(asset.lower()).name == tmpl_name:
                        if _add_target(asset, f"Template referenced via render_template in {insp.file_path}"):
                            return connected

        frontend_sig = insp.data.get("frontend_signals", {})
        if isinstance(frontend_sig, dict) and frontend_sig.get("parsed"):
            for src in frontend_sig.get("script_srcs", []):
                src_name = PurePosixPath(str(src).lower()).name
                for asset in asset_files:
                    if PurePosixPath(asset.lower()).name == src_name:
                        if _add_target(asset, f"Script referenced by {insp.file_path}"):
                            return connected
            for js_imp in frontend_sig.get("js_imports", []):
                resolved_js = _resolve_relative_js_import(insp.file_path, str(js_imp.get("module", "")), asset_files)
                if resolved_js and _add_target(resolved_js, f"ES/TS import from {insp.file_path} (`{js_imp.get('module')}`)"):
                    return connected

    # 2. Architectural layer & workflow continuity (routes, services, persistence, training, model loading)
    workflow_stage_tokens = (
        ("route", "Backend route handler in workflow"),
        ("controller", "Controller module in workflow"),
        ("service", "Service layer module in workflow"),
        ("train", "Model training module in workflow"),
        ("feedback", "Feedback handling or persistence module in workflow"),
        ("persist", "Persistence module in workflow"),
        ("store", "Data store/persistence module in workflow"),
        ("model", "Model loading/saving module in workflow"),
        ("predict", "Prediction module in workflow"),
    )
    for fp in py_files:
        if _is_test_path(fp):
            continue
        fp_lower = fp.lower()
        for token, reason in workflow_stage_tokens:
            if token in fp_lower:
                if _add_target(fp, reason):
                    return connected
                break

    for asset in asset_files:
        asset_lower = asset.lower()
        if any(tok in asset_lower for tok in ("feedback", "api.", "client.", "app.js", "main.js", "index.html")):
            if _add_target(asset, "Frontend UI/API client asset in workflow"):
                return connected

    # 3. Related test files (prioritize tests whose stem matches inspected modules)
    test_py_files = [fp for fp in py_files if _is_test_path(fp)]
    prioritized_tests = sorted(
        test_py_files,
        key=lambda fp: (0 if any(stem in fp.lower() for stem in inspected_stems) else 1, fp),
    )
    for fp in prioritized_tests:
        if _add_target(fp, "Related test suite exercising inspected workflow"):
            return connected

    return connected


def build_workflow_trace(inspections: list[ToolResult]) -> WorkflowTrace:
    """Build an explicit epistemic trace distinguishing direct, inferred, and unused relationships."""
    file_ast: dict[str, dict[str, Any]] = {}
    defined_fn_map: dict[str, list[str]] = {}
    fn_role_map: dict[tuple[str, str], str] = {}
    workflow_roles: dict[str, list[str]] = {}
    artifact_literals_by_file: dict[str, list[str]] = {}
    silent_excepts: list[str] = []

    imports_list: list[str] = []
    unused_imports_list: list[str] = []
    direct_calls: list[str] = []
    method_calls: list[str] = []
    class_inheritance: list[str] = []
    inferred_relationships: list[str] = []
    structured_relationships: list[dict[str, Any]] = []
    seen_edges: set[str] = set()

    def _add_rel(
        *,
        source_file: str,
        target: str,
        relationship_type: str,
        evidence_location: str,
        certainty: str,
        explanation: str,
    ) -> None:
        if len(structured_relationships) < 80:
            structured_relationships.append(
                {
                    "source_file": source_file,
                    "target": target,
                    "relationship_type": relationship_type,
                    "evidence_location": evidence_location,
                    "certainty": certainty,
                    "explanation": explanation,
                }
            )

    frontend_submissions: list[dict[str, Any]] = []
    backend_routes: list[dict[str, Any]] = []
    validation_and_persistence: list[dict[str, Any]] = []
    model_saving: list[dict[str, Any]] = []
    prediction_loading: list[dict[str, Any]] = []
    connected_tests: list[dict[str, Any]] = []

    inspected_paths_set = {insp.file_path for insp in inspections if insp.success and insp.file_path}

    for insp in inspections:
        if not insp.success or not insp.file_path:
            continue
        fp = insp.file_path

        # Frontend HTML/JS/TS signals
        fsig = insp.data.get("frontend_signals", {})
        if isinstance(fsig, dict) and fsig.get("parsed"):
            for form in fsig.get("forms", []):
                frontend_submissions.append(
                    {
                        "file_path": fp,
                        "line": form.get("line"),
                        "element_type": "form",
                        "target_url": form.get("action"),
                        "method": str(form.get("method", "GET")).upper(),
                        "id": form.get("id"),
                    }
                )
            for btn in fsig.get("buttons", []):
                frontend_submissions.append(
                    {
                        "file_path": fp,
                        "line": btn.get("line"),
                        "element_type": "button",
                        "id": btn.get("id"),
                        "label": btn.get("label"),
                    }
                )
            for req in fsig.get("requests", []):
                frontend_submissions.append(
                    {
                        "file_path": fp,
                        "line": req.get("line"),
                        "element_type": f"js_{req.get('client', 'fetch')}",
                        "target_url": req.get("url"),
                        "method": req.get("method", "POST"),
                    }
                )
            for js_imp in fsig.get("js_imports", []):
                mod_spec = str(js_imp.get("module", ""))
                syms = ", ".join(js_imp.get("symbols", [])) or "*"
                line_no = js_imp.get("line", 1)
                imp_desc = f"{fp} imports `{syms}` from `{mod_spec}` (L{line_no})"
                if imp_desc not in imports_list:
                    imports_list.append(imp_desc)
                _add_rel(
                    source_file=fp,
                    target=mod_spec,
                    relationship_type="import",
                    evidence_location=f"{fp}:{line_no}",
                    certainty="direct",
                    explanation=f"ES/TS module import `{syms}` from `{mod_spec}`.",
                )

        ast_data = insp.data.get("ast", {})
        if not isinstance(ast_data, dict) or not ast_data.get("parsed"):
            continue
        file_ast[fp] = ast_data
        if ast_data.get("artifact_literals"):
            artifact_literals_by_file[fp] = list(ast_data["artifact_literals"])
        for se in ast_data.get("silent_excepts", []):
            if isinstance(se, dict):
                silent_excepts.append(f"{fp}:{se.get('function')} (L{se.get('line')})")

        for cls in ast_data.get("classes", []):
            if not isinstance(cls, dict):
                continue
            bases = [str(b) for b in cls.get("bases", []) if b]
            if bases:
                cls_desc = f"{fp}:{cls.get('name')} (L{cls.get('start_line')}) inherits {', '.join(bases)}"
                if cls_desc not in class_inheritance:
                    class_inheritance.append(cls_desc)
                _add_rel(
                    source_file=fp,
                    target=f"{cls.get('name')}({', '.join(bases)})",
                    relationship_type="class_inheritance",
                    evidence_location=f"{fp}:{cls.get('start_line')}",
                    certainty="direct",
                    explanation=f"Class `{cls.get('name')}` subclasses `{', '.join(bases)}`.",
                )

        for imp in ast_data.get("imports", []):
            mod = str(imp.get("module") or "")
            names = [str(n) for n in imp.get("names", [])]
            line_no = imp.get("line", 1)
            is_used = bool(imp.get("used_in_file", True))
            if mod:
                imp_desc = f"{fp} imports `{', '.join(names)}` from `{mod}`" + ("" if is_used else " [unused]")
                if imp_desc not in imports_list:
                    imports_list.append(imp_desc)
                _add_rel(
                    source_file=fp,
                    target=f"{mod}:{', '.join(names)}",
                    relationship_type="import" if is_used else "unused_import",
                    evidence_location=f"{fp}:{line_no}",
                    certainty="direct" if is_used else "unused_import",
                    explanation=(
                        f"Static import from `{mod}`"
                        if is_used
                        else f"Imported `{', '.join(names)}` from `{mod}`, but no call or reference was found in `{fp}`."
                    ),
                )

        for uimp in ast_data.get("unused_imports", []):
            if isinstance(uimp, dict):
                u_mod = str(uimp.get("module") or "")
                u_names = ", ".join(str(n) for n in uimp.get("names", []))
                u_line = uimp.get("line", 1)
                u_desc = f"{fp}:{u_line} imports `{u_names}` from `{u_mod}` (imported but never referenced/called)"
                if u_desc not in unused_imports_list:
                    unused_imports_list.append(u_desc)

        for fn in ast_data.get("functions", []):
            if not isinstance(fn, dict):
                continue
            fn_name = str(fn.get("name", ""))
            if not fn_name:
                continue
            defined_fn_map.setdefault(fn_name, []).append(fp)
            role = str(fn.get("workflow_role", "helper"))
            fn_role_map[(fp, fn_name)] = role
            routes = list(fn.get("route_paths", []))
            calls = list(fn.get("calls", []))
            artifacts = list(fn.get("artifact_literals", []))
            start_line = fn.get("start_line")
            assertion_lines = list(fn.get("assertion_lines", []))

            label = f"{fp}:{fn_name} (L{start_line})"
            if routes:
                label += f" [routes: {', '.join(routes)}]"
            workflow_roles.setdefault(role, []).append(label)

            if role == "route_handler":
                backend_routes.append(
                    {
                        "file_path": fp,
                        "function": fn_name,
                        "line": start_line,
                        "routes": routes,
                        "calls": calls,
                    }
                )
                for rt in routes:
                    _add_rel(
                        source_file=fp,
                        target=f"{rt} -> {fn_name}",
                        relationship_type="route_to_handler",
                        evidence_location=f"{fp}:{start_line}",
                        certainty="direct",
                        explanation=f"Decorator binds HTTP route `{rt}` to `{fn_name}`.",
                    )
            if role == "persistence" or any(
                c in ("execute", "commit", "connect", "dump", "write") for c in calls
            ):
                if role in ("persistence", "route_handler"):
                    validation_and_persistence.append(
                        {
                            "file_path": fp,
                            "function": fn_name,
                            "line": start_line,
                            "calls": calls,
                            "artifacts": artifacts,
                        }
                    )
            if role == "model_training":
                model_saving.append(
                    {
                        "file_path": fp,
                        "function": fn_name,
                        "line": start_line,
                        "calls": calls,
                        "artifacts": artifacts,
                    }
                )
            if role == "model_loading" or (role == "prediction" and any(c in ("load", "load_model") for c in calls)):
                prediction_loading.append(
                    {
                        "file_path": fp,
                        "function": fn_name,
                        "line": start_line,
                        "calls": calls,
                        "artifacts": artifacts,
                    }
                )
            if role == "test_function":
                connected_tests.append(
                    {
                        "file_path": fp,
                        "function": fn_name,
                        "line": start_line,
                        "calls": calls,
                        "assertion_lines": assertion_lines,
                    }
                )

    # Build direct calls, method calls, service/DB/test links vs inferred same-name relationships
    for fp, ast_data in file_ast.items():
        local_fns = {
            str(fn.get("name"))
            for fn in ast_data.get("functions", [])
            if isinstance(fn, dict)
        }
        imported_symbols: dict[str, str] = {}
        imported_modules: dict[str, str] = {}
        for imp in ast_data.get("imports", []):
            mod = str(imp.get("module") or "")
            aliases = imp.get("aliases", {})
            if isinstance(aliases, dict):
                for local_name in aliases:
                    imported_symbols[str(local_name)] = mod
            if mod:
                imported_modules[mod.split(".")[-1]] = mod

        for fn in ast_data.get("functions", []):
            if not isinstance(fn, dict):
                continue
            caller = str(fn.get("name", ""))
            caller_role = str(fn.get("workflow_role", "helper"))
            for call in fn.get("detailed_calls", []):
                if not isinstance(call, dict):
                    continue
                callee = str(call.get("name", ""))
                qualifier = call.get("qualifier")
                call_kind = str(call.get("call_kind") or ("method_call" if qualifier else "function_call"))
                line = call.get("line")

                target_file_direct: str | None = None
                edge_note = ""
                if callee in local_fns and not qualifier:
                    target_file_direct = fp
                    edge_note = "direct same-file call"
                elif callee in imported_symbols and not qualifier:
                    target_files = [t for t in defined_fn_map.get(callee, []) if t != fp]
                    if len(target_files) == 1:
                        target_file_direct = target_files[0]
                        edge_note = f"direct imported call via `{imported_symbols[callee]}`"
                elif qualifier and str(qualifier) in imported_modules:
                    mod_name = imported_modules[str(qualifier)]
                    target_files = [
                        t
                        for t in defined_fn_map.get(callee, [])
                        if t != fp and mod_name.split(".")[-1] in PurePosixPath(t).stem
                    ]
                    if len(target_files) == 1:
                        target_file_direct = target_files[0]
                        edge_note = f"direct module method call `{qualifier}.{callee}`"

                if target_file_direct is not None:
                    edge = f"{fp}:{caller} -> {target_file_direct}:{callee} ({edge_note} at L{line})"
                    if edge not in seen_edges:
                        seen_edges.add(edge)
                        direct_calls.append(edge)
                        target_role = fn_role_map.get((target_file_direct, callee), "helper")
                        rel_type = call_kind if not qualifier else "method_call"
                        if caller_role == "test_function" and target_role != "test_function":
                            rel_type = "test_to_implementation"
                        elif caller_role == "route_handler" and target_role in ("helper", "persistence", "prediction"):
                            rel_type = "service_to_database" if target_role == "persistence" else "handler_to_service"
                        elif target_role == "persistence":
                            rel_type = "service_to_database"
                        _add_rel(
                            source_file=f"{fp}:{caller}",
                            target=f"{target_file_direct}:{callee}",
                            relationship_type=rel_type,
                            evidence_location=f"{fp}:{line}",
                            certainty="direct",
                            explanation=f"Static AST confirmed {edge_note} from `{caller}` to `{callee}`.",
                        )
                    if qualifier and f"{fp}:{caller} -> {qualifier}.{callee} (L{line})" not in method_calls:
                        method_calls.append(f"{fp}:{caller} -> {qualifier}.{callee} (L{line})")
                    continue

                if qualifier:
                    mc_desc = f"{fp}:{caller} -> {qualifier}.{callee}() (method call at L{line})"
                    if mc_desc not in method_calls:
                        method_calls.append(mc_desc)

                other_files = [t for t in defined_fn_map.get(callee, []) if t != fp]
                if other_files:
                    ambig_note = (
                        f"definitions in {', '.join(other_files[:3])}"
                        if len(other_files) > 1
                        else f"definition in {other_files[0]}"
                    )
                    rel = (
                        f"{fp}:{caller} calls `{callee}` (L{line}); "
                        f"symbol with same name defined in {other_files[0]} (import not statically linked — {ambig_note})"
                    )
                    if rel not in seen_edges:
                        seen_edges.add(rel)
                        inferred_relationships.append(rel)
                        _add_rel(
                            source_file=f"{fp}:{caller}",
                            target=f"{other_files[0]}:{callee}",
                            relationship_type="inferred_same_name",
                            evidence_location=f"{fp}:{line}",
                            certainty="inferred",
                            explanation=(
                                f"`{callee}` is called without an explicit static import link to {other_files[0]} "
                                f"({ambig_note}); similarity by name alone is unverified."
                            ),
                        )

    # Link frontend requests/forms to backend routes statically (explicitly labeled inferred)
    route_lookup: dict[str, str] = {}
    for br in backend_routes:
        for rt in br.get("routes", []):
            route_lookup[str(rt).rstrip("/") or "/"] = f"{br['file_path']}:{br['function']} (L{br['line']})"
    for sub in frontend_submissions:
        target_url = sub.get("target_url")
        if target_url:
            norm_url = str(target_url).rstrip("/") or "/"
            if norm_url in route_lookup:
                rel = (
                    f"{sub['file_path']}:{sub['element_type']} (L{sub['line']}) -> "
                    f"{route_lookup[norm_url]} (inferred HTTP route match for '{target_url}')"
                )
                if rel not in seen_edges:
                    seen_edges.add(rel)
                    inferred_relationships.append(rel)
                    _add_rel(
                        source_file=f"{sub['file_path']}:{sub['element_type']}",
                        target=route_lookup[norm_url],
                        relationship_type="frontend_to_backend",
                        evidence_location=f"{sub['file_path']}:{sub['line']}",
                        certainty="inferred",
                        explanation=f"Static URL string '{target_url}' matches backend route decorator (runtime request/response not executed).",
                    )

    # Link shared model artifacts between saving and loading (inferred relationship)
    for saver in model_saving:
        saver_arts = {PurePosixPath(a.lower()).name for a in saver.get("artifacts", [])}
        for loader in prediction_loading:
            loader_arts = {PurePosixPath(a.lower()).name for a in loader.get("artifacts", [])}
            shared = sorted(saver_arts & loader_arts)
            if shared:
                rel = (
                    f"{saver['file_path']}:{saver['function']} saves {shared} -> "
                    f"{loader['file_path']}:{loader['function']} loads {shared} (inferred shared artifact)"
                )
                if rel not in seen_edges:
                    seen_edges.add(rel)
                    inferred_relationships.append(rel)

    feedback_to_training_link = _assess_feedback_to_training_link(
        file_ast=file_ast,
        validation_and_persistence=validation_and_persistence,
        model_saving=model_saving,
    )

    unverified_assumptions = [
        "Static AST and regex asset inspection only: runtime variable values, HTTP payloads, database contents, and full inter-procedural dataflow were not executed.",
    ]
    if unused_imports_list:
        unverified_assumptions.append(
            f"Detected {len(unused_imports_list)} imported symbol(s) with no static calls or references in importing file(s); runtime dynamic getattr/eval usage was not checked."
        )
    if artifact_literals_by_file:
        unverified_assumptions.append(
            "Serialized models and database files referenced as string literals were not loaded or executed during inspection."
        )
    if not any(_is_test_path(p) for p in inspected_paths_set):
        unverified_assumptions.append(
            "No connected test file was inspected in this trace; runtime test assertions remain unknown."
        )

    workflow_map = {
        "frontend_submission": frontend_submissions,
        "backend_routes": backend_routes,
        "validation_and_persistence": validation_and_persistence,
        "feedback_to_training_link": feedback_to_training_link,
        "model_and_vectorizer_saving": model_saving,
        "prediction_loading": prediction_loading,
        "connected_tests": connected_tests,
    }

    return WorkflowTrace(
        imports=imports_list[:30],
        unused_imports=unused_imports_list[:15],
        direct_calls=direct_calls[:30],
        method_calls=method_calls[:20],
        class_inheritance=class_inheritance[:15],
        inferred_relationships=inferred_relationships[:25],
        structured_relationships=structured_relationships,
        workflow_roles=workflow_roles,
        artifact_literals_by_file=artifact_literals_by_file,
        silent_excepts=silent_excepts,
        unverified_assumptions=unverified_assumptions,
        workflow_map=workflow_map,
    )


def evaluate_investigation_coverage(
    *,
    parsed: ParsedBugReport,
    ranked_candidates: list[RankedCandidate],
    inspections: list[ToolResult],
    workflow_trace: WorkflowTrace,
    all_repo_files: list[str],
    searched_queries: list[str],
    max_inspected_files: int = 10,
    max_candidate_files: int = 12,
    elapsed_seconds: float = 0.0,
    max_duration_seconds: float = 45.0,
    skipped_items: list[str] | None = None,
) -> CoverageAudit:
    """Evaluate localization breadth/depth and identify unexamined paths before concluding."""
    inspected_files = {insp.file_path for insp in inspections if insp.success and insp.file_path}
    parsing_failures = [
        f"{insp.file_path}: {insp.data.get('ast', {}).get('syntax_error')}"
        for insp in inspections
        if insp.success and insp.file_path.endswith(".py") and insp.data.get("ast", {}).get("parsed") is False
    ]

    top_code = [
        cand.file_path
        for cand in ranked_candidates[:max_candidate_files]
        if cand.file_role in ("implementation", "test") and cand.file_path not in inspected_files
    ]
    searched_lower = {q.lower() for q in searched_queries}
    unsearched_terms = [
        term
        for term in (parsed.identifiers + parsed.routes + parsed.domain_terms + parsed.concept_synonyms)
        if term.lower() not in searched_lower and term.lower() not in _STOPWORDS
    ][:6]

    missing_layers: list[str] = []
    roles_present = set(workflow_trace.workflow_roles.keys())
    has_frontend = bool(workflow_trace.workflow_map.get("frontend_submission"))
    has_routes = bool(workflow_trace.workflow_map.get("backend_routes"))
    has_tests = bool(workflow_trace.workflow_map.get("connected_tests"))
    repo_has_tests = any(_is_test_path(fp) for fp in all_repo_files)

    if "frontend_ui" in parsed.architectural_layers and not has_frontend:
        missing_layers.append("frontend UI/API client files were not confirmed in inspected targets")
    if has_frontend and not has_routes and any(fp.endswith(".py") for fp in all_repo_files):
        missing_layers.append("frontend actions inspected without matching backend route handlers")
    if "persistence" in parsed.architectural_layers and "persistence" not in roles_present:
        missing_layers.append("persistence/storage layer not yet localized")
    if repo_has_tests and not has_tests:
        missing_layers.append("existing test files in repository not yet connected to inspected code")

    unresolved_relationships = [
        rel
        for rel in workflow_trace.inferred_relationships[:5]
        if "import not statically linked" in rel or "inferred HTTP route match" in rel
    ]

    limits_reached: list[str] = []
    if len(inspected_files) >= max_inspected_files:
        limits_reached.append(f"max_inspected_files ({max_inspected_files})")
    if elapsed_seconds >= max_duration_seconds:
        limits_reached.append(f"max_investigation_duration_seconds ({max_duration_seconds}s)")

    has_strong_static_signal = any(
        bool(insp.data.get("ast", {}).get("repeated_calls"))
        or bool(insp.data.get("ast", {}).get("silent_excepts"))
        for insp in inspections
        if insp.success
    )
    needs_recovery = (
        not limits_reached
        and (
            bool(top_code[:3])
            or (not has_strong_static_signal and bool(unsearched_terms))
            or (repo_has_tests and not has_tests)
        )
    )

    return CoverageAudit(
        needs_recovery=needs_recovery,
        uninspected_candidates=top_code[:8],
        unsearched_terms=unsearched_terms,
        missing_layers=missing_layers,
        unresolved_relationships=unresolved_relationships,
        parsing_failures=parsing_failures,
        skipped_items=list(skipped_items or []),
        limits_reached=limits_reached,
    )


def _assess_feedback_to_training_link(
    *,
    file_ast: dict[str, dict[str, Any]],
    validation_and_persistence: list[dict[str, Any]],
    model_saving: list[dict[str, Any]],
) -> dict[str, Any]:
    """Strictly verify whether inspected training code reads/incorporates persisted feedback."""
    if not model_saving:
        return {
            "connected": "unverified",
            "evidence": [],
            "explanation": "No model training function was observed among inspected files.",
        }

    feedback_persistence_files: set[str] = set()
    feedback_fn_names: set[str] = set()
    feedback_stores: set[str] = set()

    for item in validation_and_persistence:
        fp = str(item["file_path"])
        fn = str(item["function"])
        if "feedback" in fp.lower() or "feedback" in fn.lower() or any(
            "feedback" in str(a).lower() for a in item.get("artifacts", [])
        ):
            feedback_persistence_files.add(fp)
            feedback_fn_names.add(fn)
            candidate_artifacts = list(item.get("artifacts", [])) + list(
                file_ast.get(fp, {}).get("artifact_literals", [])
            )
            for art in candidate_artifacts:
                art_name = PurePosixPath(str(art).lower()).name
                if any(art_name.endswith(ext) for ext in _DATA_STORE_EXTS) and (
                    "feedback" in art_name or item.get("artifacts")
                ):
                    feedback_stores.add(art_name)

    if not feedback_persistence_files:
        return {
            "connected": "unverified",
            "evidence": [],
            "explanation": "No persisted feedback writer was observed to compare against training.",
        }

    training_evidence: list[str] = []
    for tr in model_saving:
        tr_file = str(tr["file_path"])
        tr_fn = str(tr["function"])
        ast_data = file_ast.get(tr_file, {})
        tr_imports = " ".join(str(imp.get("module") or "") for imp in ast_data.get("imports", []))
        tr_imported_names = {
            str(name)
            for imp in ast_data.get("imports", [])
            for name in imp.get("names", [])
        }
        tr_calls = {str(c) for c in tr.get("calls", [])}
        tr_artifacts = {PurePosixPath(str(a).lower()).name for a in tr.get("artifacts", [])}

        shared_stores = sorted(feedback_stores & tr_artifacts)
        feedback_readers = sorted(
            name for name in (tr_calls | tr_imported_names) if "feedback" in name.lower()
        )
        imports_feedback_mod = any(
            PurePosixPath(fp).stem in tr_imports for fp in feedback_persistence_files
        )

        if shared_stores or feedback_readers or imports_feedback_mod:
            if shared_stores:
                training_evidence.append(f"{tr_file}:{tr_fn} references shared store {shared_stores}")
            if feedback_readers:
                training_evidence.append(f"{tr_file}:{tr_fn} invokes/imports {feedback_readers}")
            if imports_feedback_mod:
                training_evidence.append(f"{tr_file} imports feedback persistence module")

    if training_evidence:
        return {
            "connected": True,
            "evidence": training_evidence,
            "explanation": (
                "Static code evidence shows training references persisted feedback: "
                + "; ".join(training_evidence)
            ),
        }

    train_locs = [f"{tr['file_path']}:{tr['function']} (L{tr['line']})" for tr in model_saving]
    persist_locs = sorted(feedback_persistence_files)
    return {
        "connected": False,
        "evidence": [
            f"Feedback persistence observed in {persist_locs} (stores: {sorted(feedback_stores) or ['in-function SQL/file']})",
            f"Training function(s) {train_locs} show no static import, call, or shared feedback store reference",
        ],
        "explanation": (
            f"Static inspection found feedback persistence in {persist_locs}, while training function(s) "
            f"{train_locs} contain no import, call, or shared data-store reference to persisted feedback. "
            "No code evidence indicates persisted feedback is incorporated into retraining."
        ),
    }


def _find_artifact_mismatch(trace: WorkflowTrace) -> tuple[str, list[str], str, list[str]] | None:
    """Detect mismatched serialized ML model paths between training/saving and loading/predicting."""
    train_files = {
        entry.split(":")[0]
        for entry in trace.workflow_roles.get("model_training", [])
    }
    predict_files = {
        entry.split(":")[0]
        for entry in (
            trace.workflow_roles.get("model_loading", [])
            + trace.workflow_roles.get("prediction", [])
            + trace.workflow_roles.get("route_handler", [])
        )
    }
    if not train_files:
        return None

    model_artifacts_by_file: dict[str, set[str]] = {}
    for fp, literals in trace.artifact_literals_by_file.items():
        model_names = {
            PurePosixPath(lit.lower()).name
            for lit in literals
            if any(lit.lower().endswith(ext) for ext in _MODEL_ARTIFACT_EXTS)
        }
        if model_names:
            model_artifacts_by_file[fp] = model_names

    relevant_files = train_files | predict_files
    scoped = {fp: names for fp, names in model_artifacts_by_file.items() if fp in relevant_files}
    if len(scoped) < 2:
        return None

    unique_sets = list(scoped.values())
    intersection = set.intersection(*unique_sets)
    union = set.union(*unique_sets)
    if union and not intersection:
        desc = [f"{fp}: {sorted(vals)}" for fp, vals in scoped.items()]
        return (
            "model_artifact_mismatch",
            desc,
            (
                f"Inspected model training/loading modules reference disjoint serialized model artifacts "
                f"({'; '.join(desc)}) with no shared model filename."
            ),
            list(scoped.keys()),
        )
    return None


def synthesize_deterministic_hypothesis(
    parsed: ParsedBugReport,
    repo_summary: dict[str, Any],
    ranked_candidates: list[RankedCandidate],
    inspections: list[ToolResult],
    workflow_trace: WorkflowTrace | None = None,
    coverage_audit: CoverageAudit | None = None,
) -> HypothesisSynthesis:
    """Form an evidence-cited hypothesis only when defensible static defect evidence exists."""
    file_count = int(repo_summary.get("file_count", 0))
    test_files = list(repo_summary.get("test_files", []))
    languages = [
        f"{item.get('language')} ({item.get('file_count')})"
        for item in repo_summary.get("detected_languages", [])
    ]

    confirmed_facts = [
        f"Repository contains {file_count} inspectable files"
        + (f" across languages: {', '.join(languages)}." if languages else "."),
        f"Parsed {len(parsed.keywords)} technical search target(s): {', '.join(parsed.keywords) or 'none'}.",
    ]
    if test_files:
        confirmed_facts.append(
            f"Detected {len(test_files)} test file(s): {', '.join(test_files[:5])}."
        )
    else:
        confirmed_facts.append("No test files were detected under standard test naming conventions.")

    trace = workflow_trace or build_workflow_trace(inspections)
    if trace.direct_calls or trace.inferred_relationships or trace.unused_imports:
        confirmed_facts.append(
            f"Workflow trace observed {len(trace.imports)} import(s) ({len(trace.unused_imports)} unused), "
            f"{len(trace.direct_calls)} direct call(s), and {len(trace.inferred_relationships)} inferred relationship(s)."
        )
    fb_link = trace.workflow_map.get("feedback_to_training_link", {})
    if isinstance(fb_link, dict) and fb_link.get("explanation"):
        confirmed_facts.append(f"Feedback-to-training check: {fb_link['explanation']}")

    code_candidates = [
        cand for cand in ranked_candidates if cand.file_role in ("implementation", "test")
    ]
    inspected_code_files = [
        insp.file_path for insp in inspections if insp.success and insp.file_path
    ]

    if not ranked_candidates or not code_candidates:
        return HypothesisSynthesis(
            confirmed_facts=confirmed_facts,
            hypothesis=None,
            confidence_level="insufficient",
            outcome_status="insufficient_evidence",
            confidence_explanation=(
                "Insufficient evidence: deterministic search found 0 relevant implementation or test code matches "
                f"for extracted targets ({', '.join(parsed.keywords) or 'none'}). "
                "Incidental matches in documentation or HTML/CSS templates alone cannot justify a root-cause hypothesis."
            ),
            missing_information=[
                "Relevant Python/backend function names, module paths, or exception stack traces.",
                "Concrete reproduction inputs and expected vs. observed outputs.",
                "Test execution results reproducing the failure.",
            ],
            suggested_next_step="Provide exact symbol names, stack traces, or run the repository test suite.",
        )

    top_candidate = code_candidates[0]

    chained_findings: list[tuple[str, dict[str, Any]]] = []
    for inspection in inspections:
        if not inspection.success or not inspection.file_path:
            continue
        ast_data = inspection.data.get("ast", {})
        if not isinstance(ast_data, dict):
            continue
        for rep in ast_data.get("repeated_calls", []):
            if isinstance(rep, dict) and rep.get("pattern") == "sequential_chained_duplicate":
                chained_findings.append((inspection.file_path, rep))

    artifact_mismatch = _find_artifact_mismatch(trace)
    feedback_symptom_reported = bool(
        parsed.symptoms
        and any(
            tok in " ".join(parsed.symptoms).lower()
            for tok in ("feedback", "retrain", "incorporat", "ignor")
        )
    )

    contradicting_evidence: list[str] = []
    supporting_evidence: list[str] = []

    # Check if two distinct implementation files show competing static defect signals
    distinct_defect_files = {fp for fp, _ in chained_findings} | {
        se.split(":")[0]
        for se in trace.silent_excepts
        if any(c.file_path == se.split(":")[0] and c.file_role == "implementation" for c in ranked_candidates[:5])
    }
    if len(distinct_defect_files) >= 2:
        contradicting_evidence.append(
            f"Multiple candidate files ({', '.join(sorted(distinct_defect_files))}) exhibit separate static anomaly patterns; static inspection alone cannot confirm which causes the reported symptom."
        )

    if chained_findings:
        target_file, rep = chained_findings[0]
        caller = rep.get("caller")
        callee = rep.get("callee")
        lines = rep.get("lines", [])
        chained_var = rep.get("chained_var")
        supporting_evidence.append(f"{target_file}:{caller} lines {lines} chained call to `{callee}` via `{chained_var}`")
        hypothesis = (
            f"Unverified hypothesis (Deterministic Limited Mode): Evidence in `{target_file}` "
            f"(function `{caller}`, lines {lines}) shows `{callee}` invoked sequentially and chained "
            f"through `{chained_var}`. Re-applying `{callee}` to its own output plausibly explains "
            f"an over-transformed or compounded result"
            + (f" relative to expected behavior ({parsed.expected_behavior}). " if parsed.expected_behavior else ". ")
            + f"Alternative explanation: `{callee}` could be intentionally applied in stages if `{caller}` "
            "requires multi-pass transformation; runtime test execution is required to confirm."
        )
        confidence_level = "low" if contradicting_evidence else "medium"
        outcome_status = "weak_hypothesis" if contradicting_evidence else "strongly_supported_hypothesis"
        confidence_explanation = (
            f"{confidence_level.capitalize()} confidence (deterministic static AST): `{target_file}` matched search targets "
            f"({', '.join(top_candidate.matched_keywords)}), and static AST inspection observed chained "
            f"sequential invocation of `{callee}` on `{chained_var}` at lines {lines}. "
            + ("Competing anomalies were found in another candidate file. " if contradicting_evidence else "")
            + "Confidence is bounded because runtime pytest execution is required to confirm."
        )
        suggested_next_step = f"Run repository pytest suite against `{target_file}` to reproduce or refute the hypothesis."
    elif artifact_mismatch is not None:
        _, cited_items, mismatch_summary, cited_files = artifact_mismatch
        supporting_evidence.extend(cited_items)
        hypothesis = (
            f"Unverified hypothesis (Deterministic Limited Mode): Workflow tracing across "
            f"{', '.join(cited_files)} observed a serialized artifact filename mismatch: {mismatch_summary} "
            f"(evidence: {'; '.join(cited_items)}). If prediction loads a stale or missing artifact path, "
            "classification output will diverge from newly trained models or fail on load. "
            "Alternative explanation: an external build/deployment script or configuration file may rename or symlink the artifact at runtime."
        )
        confidence_level = "low" if contradicting_evidence else "medium"
        outcome_status = "weak_hypothesis" if contradicting_evidence else "strongly_supported_hypothesis"
        confidence_explanation = (
            f"{confidence_level.capitalize()} confidence (cross-file static workflow trace): inspected training and prediction modules "
            "reference disjoint serialized artifact filenames, which can break model loading or cause stale predictions. "
            "Runtime environment inspection and pytest execution are required to verify."
        )
        suggested_next_step = "Verify configured artifact filenames on disk and run prediction/training integration tests."
    elif feedback_symptom_reported and fb_link.get("connected") is False:
        ev_list = list(fb_link.get("evidence", []))
        supporting_evidence.extend(ev_list)
        hypothesis = (
            "Unverified hypothesis (Deterministic Limited Mode): Static workflow tracing observed feedback "
            f"persistence in the backend, whereas inspected training code shows no import, call, or shared data-store "
            f"reference to persisted feedback ({'; '.join(ev_list)}). Consequently, retraining does not incorporate "
            "submitted feedback. Alternative explanation: an external ETL/batch script or uninspected module may merge "
            "persisted feedback into the training dataset before training runs."
        )
        confidence_level = "medium"
        outcome_status = "strongly_supported_hypothesis"
        confidence_explanation = (
            "Medium confidence (static workflow continuity check): both feedback persistence and training functions "
            "were inspected, and no static link from persisted feedback to training was found. Runtime execution and "
            "data inspection are required to confirm."
        )
        suggested_next_step = "Inspect retraining entrypoints and run an end-to-end feedback-to-retraining test."
    elif trace.silent_excepts and any(
        se.split(":")[0] in [c.file_path for c in code_candidates[:3]] for se in trace.silent_excepts
    ):
        matched_se = [
            se for se in trace.silent_excepts if se.split(":")[0] in [c.file_path for c in code_candidates[:3]]
        ]
        supporting_evidence.extend(matched_se[:3])
        se_file = matched_se[0].split(":")[0]
        if len(distinct_defect_files) >= 2:
            contradicting_evidence.append(
                f"Silent exception handlers appear in multiple files ({', '.join(matched_se[:3])}); ambiguity remains about which failure path is hit at runtime."
            )
        hypothesis = (
            f"Unverified hypothesis (Deterministic Limited Mode): Static AST inspection observed silent "
            f"exception suppression (`except ...: pass` / `return None`) at {matched_se[0]} inside "
            f"`{se_file}`. Swallowing exceptions on the reported workflow can mask failures or return empty/fallback values. "
            "Alternative explanation: the exception block may intentionally ignore non-critical optional errors while the root cause lies elsewhere."
        )
        confidence_level = "low"
        outcome_status = "weak_hypothesis"
        confidence_explanation = (
            f"Low confidence (deterministic static AST): localized `{se_file}` and observed "
            f"silent exception handling at {matched_se[0]}, though runtime failure logs are needed to confirm whether that branch executes."
        )
        suggested_next_step = f"Reproduce the bug or run pytest targeting `{se_file}` to observe whether that exception path triggers."
    else:
        traced_files = sorted({c.file_path for c in code_candidates[:5]} | set(inspected_code_files[:5]))
        missing_info = [
            "Runtime failure output, traceback, or failing test assertion demonstrating the defect.",
            "LLM-assisted semantic code review (no LLM API key configured in deterministic mode).",
        ]
        if coverage_audit:
            if coverage_audit.uninspected_candidates:
                missing_info.append(
                    f"Uninspected candidate files remain: {', '.join(coverage_audit.uninspected_candidates[:4])}."
                )
            if coverage_audit.missing_layers:
                missing_info.append("Missing layers: " + "; ".join(coverage_audit.missing_layers))
            if coverage_audit.limits_reached:
                missing_info.append("Investigation bounds reached: " + ", ".join(coverage_audit.limits_reached))
        return HypothesisSynthesis(
            confirmed_facts=confirmed_facts,
            hypothesis=None,
            confidence_level="insufficient",
            outcome_status="insufficient_evidence",
            confidence_explanation=(
                f"Insufficient evidence for a root-cause claim: static search and AST inspection inspected "
                f"{', '.join(inspected_code_files[:6]) or ', '.join(traced_files)} with {len(trace.direct_calls)} direct call(s), "
                f"{len(trace.unused_imports)} unused import(s), and {len(trace.inferred_relationships)} inferred relationship(s), "
                "but detected no conclusive static defect pattern (benign repeated calls and unlinked same-name symbols were excluded). "
                "Runtime execution, failing test logs, or LLM-assisted semantic analysis is required."
            ),
            missing_information=missing_info,
            contradicting_evidence=contradicting_evidence,
            suggested_next_step="Execute repository tests or inspect the remaining candidate files listed above.",
        )

    missing_information = list(trace.unverified_assumptions)
    missing_information.append("Tests have not been executed yet to reproduce the failure or verify a fix.")
    missing_information.append("LLM-assisted semantic analysis is not enabled in deterministic mode.")
    if coverage_audit and coverage_audit.missing_layers:
        missing_information.extend(coverage_audit.missing_layers)
    if not parsed.expected_behavior:
        missing_information.append("Explicit expected output or acceptance criteria was not clearly identified.")

    return HypothesisSynthesis(
        confirmed_facts=confirmed_facts,
        hypothesis=hypothesis,
        confidence_level=confidence_level,
        confidence_explanation=confidence_explanation,
        missing_information=missing_information,
        outcome_status=outcome_status,
        supporting_evidence=supporting_evidence,
        contradicting_evidence=contradicting_evidence,
        suggested_next_step=suggested_next_step,
    )
