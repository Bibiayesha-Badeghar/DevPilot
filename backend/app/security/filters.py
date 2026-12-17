"""Security and content filters for safe read-only repository inspection."""

import re
from pathlib import Path

EXCLUDED_DIRS: frozenset[str] = frozenset(
    {
        ".git",
        ".hg",
        ".svn",
        "node_modules",
        ".venv",
        "venv",
        "env",
        "__pycache__",
        ".pytest_cache",
        ".mypy_cache",
        ".ruff_cache",
        ".tox",
        ".nox",
        ".eggs",
        "dist",
        "build",
        "out",
        "target",
        "coverage",
        "htmlcov",
        ".next",
        ".nuxt",
        ".turbo",
        ".parcel-cache",
        ".idea",
        ".vscode",
    }
)

SECRET_EXTENSIONS: frozenset[str] = frozenset(
    {
        ".pem",
        ".key",
        ".p8",
        ".p12",
        ".pfx",
        ".jks",
        ".keystore",
        ".kdbx",
        ".crt",
        ".cer",
        ".der",
        ".ovpn",
        ".ppk",
        ".tfvars",
    }
)

SECRET_FILENAMES: frozenset[str] = frozenset(
    {
        ".env",
        ".npmrc",
        ".pypirc",
        ".netrc",
        "_netrc",
        ".git-credentials",
        ".htpasswd",
        ".pgpass",
        ".dockercfg",
        "id_rsa",
        "id_dsa",
        "id_ecdsa",
        "id_ed25519",
        "credentials",
        "credentials.json",
        "credentials.yml",
        "credentials.yaml",
        "credentials.toml",
        "secrets.json",
        "secrets.yml",
        "secrets.yaml",
        "secrets.toml",
        "secret.json",
        "auth.json",
        "token.json",
        "serviceaccountkey.json",
    }
)

SECRET_NAME_TOKENS: tuple[str, ...] = (
    "secret",
    "credential",
    "private_key",
    "private-key",
    "service_account",
    "service-account",
)

BINARY_EXTENSIONS: frozenset[str] = frozenset(
    {
        ".png",
        ".jpg",
        ".jpeg",
        ".gif",
        ".bmp",
        ".webp",
        ".ico",
        ".pdf",
        ".zip",
        ".tar",
        ".gz",
        ".bz2",
        ".xz",
        ".7z",
        ".rar",
        ".exe",
        ".dll",
        ".so",
        ".dylib",
        ".bin",
        ".pyc",
        ".pyo",
        ".pyd",
        ".whl",
        ".egg",
        ".class",
        ".jar",
        ".war",
        ".db",
        ".sqlite",
        ".sqlite3",
        ".woff",
        ".woff2",
        ".ttf",
        ".otf",
        ".eot",
        ".mp3",
        ".mp4",
        ".wav",
        ".avi",
        ".mov",
        ".lockb",
    }
)

LANGUAGE_EXTENSIONS: dict[str, str] = {
    ".py": "Python",
    ".pyi": "Python",
    ".ts": "TypeScript",
    ".tsx": "TypeScript",
    ".js": "JavaScript",
    ".jsx": "JavaScript",
    ".mjs": "JavaScript",
    ".cjs": "JavaScript",
    ".json": "JSON",
    ".md": "Markdown",
    ".mdx": "Markdown",
    ".yml": "YAML",
    ".yaml": "YAML",
    ".toml": "TOML",
    ".html": "HTML",
    ".htm": "HTML",
    ".css": "CSS",
    ".scss": "CSS",
    ".sql": "SQL",
    ".sh": "Shell",
    ".bash": "Shell",
    ".ps1": "PowerShell",
    ".go": "Go",
    ".rs": "Rust",
    ".java": "Java",
    ".kt": "Kotlin",
    ".c": "C",
    ".h": "C/C++",
    ".cpp": "C++",
    ".hpp": "C++",
    ".cs": "C#",
    ".rb": "Ruby",
    ".php": "PHP",
    ".ini": "INI",
    ".cfg": "Config",
    ".txt": "Text",
}

IMPORTANT_EXACT_NAMES: frozenset[str] = frozenset(
    {
        "readme",
        "readme.md",
        "readme.rst",
        "readme.txt",
        "pyproject.toml",
        "requirements.txt",
        "setup.py",
        "setup.cfg",
        "package.json",
        "tsconfig.json",
        "dockerfile",
        "docker-compose.yml",
        "docker-compose.yaml",
        "makefile",
        "pytest.ini",
        "tox.ini",
        ".gitignore",
        "cargo.toml",
        "go.mod",
        "pom.xml",
    }
)

_CREDENTIAL_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (
        re.compile(
            r"(?i)(\b(?:api[_-]?key|secret|password|passwd|pwd|token|access[_-]?key|auth[_-]?token)\b\s*[:=]\s*)(['\"])([^'\"\r\n]{4,})\2"
        ),
        r"\1\2[REDACTED]\2",
    ),
    (
        re.compile(r"(?i)(Bearer\s+)[A-Za-z0-9._\-]{12,}"),
        r"\1[REDACTED]",
    ),
    (
        re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
        "[REDACTED_AWS_KEY]",
    ),
    (
        re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}\b"),
        "[REDACTED_GITHUB_TOKEN]",
    ),
    (
        re.compile(r"\bsk-[A-Za-z0-9\-_]{16,}\b"),
        "[REDACTED_API_KEY]",
    ),
    (
        re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----"),
        "[REDACTED_PRIVATE_KEY_HEADER]",
    ),
)


def is_excluded_dir(name: str) -> bool:
    """Return True if a directory name should be excluded from inspection."""
    lowered = name.lower()
    return lowered in EXCLUDED_DIRS or lowered.endswith(".egg-info")


def is_secret_file(path: Path) -> bool:
    """Return True if the file matches known environment, key, or credential patterns."""
    name_lower = path.name.lower()
    if name_lower in SECRET_FILENAMES:
        return True
    if name_lower.startswith(".env."):
        return True
    if path.suffix.lower() in SECRET_EXTENSIONS:
        return True
    if any(token in name_lower for token in SECRET_NAME_TOKENS):
        return True
    return False


def is_excluded_path(path: Path, repo_root: Path) -> bool:
    """Return True if any path component inside repo_root is excluded or secret."""
    try:
        rel_parts = path.resolve().relative_to(repo_root.resolve()).parts
    except ValueError:
        return True
    if not rel_parts:
        return False
    for part in rel_parts[:-1]:
        if is_excluded_dir(part):
            return True
    last_part = rel_parts[-1]
    if is_excluded_dir(last_part) or is_secret_file(Path(last_part)):
        return True
    return False


def is_binary_file(path: Path, probe_bytes: int = 4096) -> bool:
    """Detect binary files via extension allow/deny and null-byte probing."""
    if path.suffix.lower() in BINARY_EXTENSIONS:
        return True
    try:
        with path.open("rb") as handle:
            chunk = handle.read(probe_bytes)
    except OSError:
        return True
    if b"\x00" in chunk:
        return True
    return False


def detect_language(path: Path) -> str | None:
    """Map a file path to a human-readable language name if known."""
    name_lower = path.name.lower()
    if name_lower == "dockerfile":
        return "Docker"
    if name_lower == "makefile":
        return "Makefile"
    return LANGUAGE_EXTENSIONS.get(path.suffix.lower())


def is_important_file(path: Path) -> bool:
    """Identify key manifest, documentation, and configuration files."""
    if is_secret_file(path):
        return False
    name_lower = path.name.lower()
    if name_lower in IMPORTANT_EXACT_NAMES:
        return True
    if name_lower.startswith("requirements") and name_lower.endswith(".txt"):
        return True
    if name_lower.startswith("vite.config."):
        return True
    return False


def redact_secrets(text: str) -> str:
    """Mask obvious credential patterns before returning text snippets."""
    masked = text
    for pattern, replacement in _CREDENTIAL_PATTERNS:
        masked = pattern.sub(replacement, masked)
    return masked
