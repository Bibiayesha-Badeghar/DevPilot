"""Registered read-only repository analysis, search, and AST/asset inspection tools."""

import ast
import re
from collections import Counter
from pathlib import Path
from typing import Any

from app.schemas.project import TreeNode
from app.security.path_guard import RepositoryPathError, resolve_safe_repo_path
from app.services.repository_service import (
    build_directory_tree,
    get_or_build_repo_index,
    read_safe_file_excerpt,
    scan_repository_summary,
)
from app.services.search_service import search_repository
from app.tools.base import BaseTool, ToolExecutionContext, ToolRegistry, ToolResult

_BUILTIN_CALLS: frozenset[str] = frozenset(
    {
        "round",
        "len",
        "str",
        "int",
        "float",
        "bool",
        "print",
        "list",
        "dict",
        "set",
        "tuple",
        "append",
        "extend",
        "isinstance",
        "range",
        "enumerate",
        "zip",
        "sorted",
        "min",
        "max",
        "sum",
        "any",
        "all",
    }
)

_ARTIFACT_EXTENSIONS: tuple[str, ...] = (
    ".pkl",
    ".pickle",
    ".joblib",
    ".h5",
    ".pt",
    ".onnx",
    ".db",
    ".sqlite",
    ".sqlite3",
    ".csv",
    ".json",
    ".model",
)

_ROUTE_DECORATORS: frozenset[str] = frozenset({"route", "get", "post", "put", "patch", "delete"})
_PERSISTENCE_SYMBOLS: frozenset[str] = frozenset(
    {"connect", "cursor", "execute", "executemany", "commit", "fetchall", "fetchone", "add", "query", "scalar"}
)
_TRAINING_SYMBOLS: frozenset[str] = frozenset(
    {"fit", "fit_transform", "train", "save_model"}
)
_MODEL_DUMP_QUALIFIERS: frozenset[str] = frozenset({"pickle", "joblib", "torch", "dill"})
_EVALUATION_SYMBOLS: frozenset[str] = frozenset(
    {
        "accuracy_score",
        "classification_report",
        "confusion_matrix",
        "f1_score",
        "precision_score",
        "recall_score",
        "roc_auc_score",
        "score",
    }
)
_LOADING_SYMBOLS: frozenset[str] = frozenset(
    {"load", "load_model", "load_artifacts", "load_vectorizer", "from_pretrained"}
)
_PREDICT_SYMBOLS: frozenset[str] = frozenset(
    {"predict", "predict_proba", "decision_function", "classify", "classify_message", "predict_spam"}
)

_FORM_RE = re.compile(r"<form\b([^>]*)>", re.IGNORECASE)
_BUTTON_RE = re.compile(r"<button\b([^>]*)>([^<]{0,80})</button>", re.IGNORECASE)
_ATTR_RE = re.compile(r"""(\w+)\s*=\s*['"]([^'"]{1,160})['"]""", re.IGNORECASE)
_FETCH_RE = re.compile(
    r"""(?:fetch\s*\(\s*['"]([^'"]+)['"](?:\s*,\s*\{[\s\S]{0,400}?method\s*:\s*['"]([A-Za-z]+)['"])?)|(?:axios\.(get|post|put|delete)\s*\(\s*['"]([^'"]+)['"])|(?:\.open\s*\(\s*['"]([A-Za-z]+)['"]\s*,\s*['"]([^'"]+)['"])""",
    re.IGNORECASE,
)
_JS_IMPORT_RE = re.compile(
    r"""^\s*import\s+(?:(?P<clause>[\s\S]{1,160}?)\s+from\s+)?['"](?P<source>[^'"]+)['"]""",
    re.MULTILINE,
)
_UI_HANDLER_RE = re.compile(
    r"""\b(onClick|onSubmit|onChange|onclick|onsubmit)\s*=\s*(?:\{\s*(?:\(\)\s*=>\s*)?([A-Za-z_][A-Za-z0-9_.\(\)]{1,60})|['"]([A-Za-z_][A-Za-z0-9_.\(\)]{1,60})['"])""",
)
_RENDER_TEMPLATE_RE = re.compile(r"""render_template\s*\(\s*['"]([^'"]+)['"]""")


def _flatten_file_paths(node: TreeNode) -> list[str]:
    """Collect relative file paths from a filtered TreeNode tree."""
    if node.type == "file":
        return [node.path]
    paths: list[str] = []
    for child in node.children or []:
        paths.extend(_flatten_file_paths(child))
    return paths


def _is_test_file(rel_path: str) -> bool:
    """Heuristically identify test files by path or filename convention."""
    lowered = rel_path.lower()
    parts = lowered.split("/")
    filename = parts[-1]
    return (
        "tests" in parts
        or "test" in parts
        or filename.startswith("test_")
        or filename.endswith("_test.py")
        or ".test." in filename
        or ".spec." in filename
    )


def _extract_call_info(node: ast.Call) -> tuple[str | None, str | None]:
    """Extract (callee_name, qualifier) from an AST Call node."""
    if isinstance(node.func, ast.Name):
        return node.func.id, None
    if isinstance(node.func, ast.Attribute):
        qualifier = node.func.value.id if isinstance(node.func.value, ast.Name) else None
        return node.func.attr, qualifier
    return None, None


def _extract_decorator_info(func_node: ast.FunctionDef | ast.AsyncFunctionDef) -> tuple[list[str], list[str]]:
    """Extract decorator names and literal route strings (e.g. '/predict')."""
    decorators: list[str] = []
    routes: list[str] = []
    for dec in func_node.decorator_list:
        if isinstance(dec, ast.Name):
            decorators.append(dec.id)
        elif isinstance(dec, ast.Attribute):
            decorators.append(dec.attr)
        elif isinstance(dec, ast.Call):
            dec_name, _ = _extract_call_info(dec)
            if dec_name:
                decorators.append(dec_name)
                if dec_name.lower() in _ROUTE_DECORATORS:
                    for arg in dec.args:
                        if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                            routes.append(arg.value)
    return decorators, routes


def _classify_workflow_role(
    *,
    fn_name: str,
    file_path: str,
    decorators: list[str],
    route_paths: list[str],
    calls: list[str],
    detailed_calls: list[dict[str, Any]] | None = None,
) -> str:
    """Classify a function's architectural role while keeping training, evaluation, and prediction distinct."""
    fn_lower = fn_name.lower()
    if _is_test_file(file_path) or fn_lower.startswith("test_"):
        return "test_function"
    if route_paths or any(dec.lower() in _ROUTE_DECORATORS for dec in decorators):
        return "route_handler"

    call_set = set(calls)
    has_model_dump = any(
        dc.get("name") == "dump" and str(dc.get("qualifier") or "").lower() in _MODEL_DUMP_QUALIFIERS
        for dc in (detailed_calls or [])
    )
    is_auth_or_validation = fn_lower.startswith(("is_", "has_", "can_", "validate_", "check_"))

    # Check training before evaluation/prediction because train_model() often evaluates on a split.
    # Avoid misclassifying auth checks (is_retrain_authorized) or JSON persistence/eval helpers (json.dump).
    if (
        (not is_auth_or_validation and ("train" in fn_lower and "retrain" not in fn_lower))
        or fn_lower in ("retrain", "retrain_model")
        or bool(call_set & _TRAINING_SYMBOLS)
        or (has_model_dump and "feedback" not in fn_lower and "eval" not in fn_lower)
    ):
        return "model_training"
    if (
        any(tok in fn_lower for tok in ("eval", "evaluate", "metrics", "score"))
        or bool(call_set & _EVALUATION_SYMBOLS)
    ):
        return "model_evaluation"
    if (
        any(tok in fn_lower for tok in ("load_model", "load_artifact", "load_vectorizer"))
        or (bool(call_set & _LOADING_SYMBOLS) and not bool(call_set & _PREDICT_SYMBOLS) and "predict" not in fn_lower and "feedback" not in fn_lower)
    ):
        return "model_loading"
    if "predict" in fn_lower or "classify" in fn_lower or bool(call_set & _PREDICT_SYMBOLS):
        return "prediction"
    if bool(call_set & _PERSISTENCE_SYMBOLS) or any(
        tok in fn_lower for tok in ("save_", "store_", "persist", "log_", "feedback", "record_")
    ):
        return "persistence"
    return "helper"


def _find_chained_calls_in_block(stmts: list[ast.stmt]) -> list[dict[str, Any]]:
    """Detect sequential `v1 = fn(...); ... v2 = fn(v1, ...)` within the same statement block."""
    chained: list[dict[str, Any]] = []
    seen_pairs: set[tuple[str, int, int]] = set()

    for idx in range(len(stmts) - 1):
        s1 = stmts[idx]
        if not (isinstance(s1, ast.Assign) and len(s1.targets) == 1 and isinstance(s1.targets[0], ast.Name)):
            continue
        if not isinstance(s1.value, ast.Call):
            continue
        c1, _ = _extract_call_info(s1.value)
        if not c1 or c1 in _BUILTIN_CALLS:
            continue
        var1 = s1.targets[0].id

        for s2 in stmts[idx + 1 :]:
            if not (isinstance(s2, ast.Assign) and len(s2.targets) == 1 and isinstance(s2.targets[0], ast.Name)):
                continue
            if not isinstance(s2.value, ast.Call):
                continue
            c2, _ = _extract_call_info(s2.value)
            if c2 != c1:
                continue
            arg_names = [a.id for a in s2.value.args if isinstance(a, ast.Name)] + [
                kw.value.id for kw in s2.value.keywords if isinstance(kw.value, ast.Name)
            ]
            if var1 in arg_names:
                pair_key = (c1, s1.lineno, s2.lineno)
                if pair_key not in seen_pairs:
                    seen_pairs.add(pair_key)
                    chained.append(
                        {
                            "callee": c1,
                            "count": 2,
                            "lines": [s1.lineno, s2.lineno],
                            "chained_var": var1,
                            "pattern": "sequential_chained_duplicate",
                        }
                    )

    for stmt in stmts:
        for child_block in ("body", "orelse", "finalbody"):
            nested = getattr(stmt, child_block, None)
            if isinstance(nested, list):
                chained.extend(_find_chained_calls_in_block(nested))
        handlers = getattr(stmt, "handlers", None)
        if isinstance(handlers, list):
            for handler in handlers:
                if hasattr(handler, "body") and isinstance(handler.body, list):
                    chained.extend(_find_chained_calls_in_block(handler.body))
    return chained


def _analyze_python_ast(source_text: str, file_path: str = "") -> dict[str, Any]:
    """Statically inspect Python AST for classes, imports, usage, roles, call chains, and artifacts."""
    try:
        tree = ast.parse(source_text)
    except SyntaxError as exc:
        return {
            "parsed": False,
            "syntax_error": f"{exc.msg} (line {exc.lineno})",
            "classes": [],
            "imports": [],
            "unused_imports": [],
            "functions": [],
            "repeated_calls": [],
            "benign_repeated_calls": [],
            "silent_excepts": [],
            "artifact_literals": [],
            "referenced_templates": [],
        }

    # Track all referenced Name ids and root Attribute ids outside import statements
    import_node_ids: set[int] = set()
    used_names: set[str] = set()
    classes: list[dict[str, Any]] = []
    fn_owner_class: dict[int, str] = {}

    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            import_node_ids.add(id(node))
            for sub in ast.walk(node):
                import_node_ids.add(id(sub))
        elif isinstance(node, ast.ClassDef):
            bases: list[str] = []
            for base in node.bases:
                if isinstance(base, ast.Name):
                    bases.append(base.id)
                elif isinstance(base, ast.Attribute):
                    bases.append(base.attr)
            methods: list[str] = []
            for item in node.body:
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    methods.append(item.name)
                    fn_owner_class[id(item)] = node.name
            classes.append(
                {
                    "name": node.name,
                    "bases": bases,
                    "start_line": node.lineno,
                    "end_line": getattr(node, "end_lineno", node.lineno),
                    "methods": methods,
                }
            )

    for node in ast.walk(tree):
        if id(node) in import_node_ids:
            continue
        if isinstance(node, ast.Name):
            used_names.add(node.id)
        elif isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name):
            used_names.add(node.value.id)

    imports: list[dict[str, Any]] = []
    unused_imports: list[dict[str, Any]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                local_name = alias.asname or alias.name.split(".")[0]
                is_used = local_name in used_names
                imp_rec = {
                    "module": alias.name,
                    "names": [alias.name],
                    "aliases": {alias.asname or alias.name: alias.name},
                    "line": node.lineno,
                    "used_in_file": is_used,
                }
                imports.append(imp_rec)
                if not is_used:
                    unused_imports.append({"module": alias.name, "names": [alias.name], "line": node.lineno})
        elif isinstance(node, ast.ImportFrom):
            names = [alias.name for alias in node.names]
            aliases = {alias.asname or alias.name: alias.name for alias in node.names}
            used_list = [local for local in aliases if local in used_names]
            unused_list = [orig for local, orig in aliases.items() if orig != "*" and local not in used_names]
            imp_rec = {
                "module": node.module,
                "level": node.level,
                "names": names,
                "aliases": aliases,
                "line": node.lineno,
                "used_in_file": bool(used_list) or ("*" in names),
            }
            imports.append(imp_rec)
            if unused_list:
                unused_imports.append({"module": node.module, "names": unused_list, "line": node.lineno})

    functions: list[dict[str, Any]] = []
    suspicious_chained_calls: list[dict[str, Any]] = []
    benign_repeated_calls: list[dict[str, Any]] = []
    all_silent_excepts: list[dict[str, Any]] = []
    all_artifacts: set[str] = set()
    referenced_templates = sorted(set(_RENDER_TEMPLATE_RE.findall(source_text)))

    def _is_clean_artifact_literal(raw: str) -> bool:
        cleaned = raw.strip()
        return (
            bool(cleaned)
            and len(cleaned) <= 120
            and not any(ch.isspace() for ch in cleaned)
            and any(cleaned.lower().endswith(ext) for ext in _ARTIFACT_EXTENSIONS)
        )

    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            if _is_clean_artifact_literal(node.value):
                all_artifacts.add(node.value.strip())

    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue

        call_counts: Counter[str] = Counter()
        call_lines: dict[str, list[int]] = {}
        ordered_calls: list[str] = []
        detailed_calls: list[dict[str, Any]] = []
        fn_artifacts: list[str] = []
        fn_silent_excepts: list[int] = []
        assertion_lines: list[int] = []

        for child in ast.walk(node):
            if isinstance(child, ast.Call):
                callee, qualifier = _extract_call_info(child)
                if callee:
                    ordered_calls.append(callee)
                    call_counts[callee] += 1
                    lineno = getattr(child, "lineno", node.lineno)
                    call_lines.setdefault(callee, []).append(lineno)
                    detailed_calls.append(
                        {
                            "name": callee,
                            "qualifier": qualifier,
                            "line": lineno,
                            "call_kind": "method_call" if qualifier else "function_call",
                        }
                    )
            elif isinstance(child, ast.Assert):
                assertion_lines.append(child.lineno)
            elif isinstance(child, ast.Constant) and isinstance(child.value, str):
                if _is_clean_artifact_literal(child.value):
                    fn_artifacts.append(child.value.strip())
                    all_artifacts.add(child.value.strip())
            elif isinstance(child, ast.ExceptHandler):
                if len(child.body) == 1 and (
                    isinstance(child.body[0], ast.Pass)
                    or (
                        isinstance(child.body[0], ast.Return)
                        and isinstance(child.body[0].value, ast.Constant)
                        and child.body[0].value.value is None
                    )
                ):
                    fn_silent_excepts.append(child.lineno)
                    all_silent_excepts.append({"function": node.name, "line": child.lineno})

        decorators, route_paths = _extract_decorator_info(node)
        unique_calls = list(dict.fromkeys(ordered_calls))
        role = _classify_workflow_role(
            fn_name=node.name,
            file_path=file_path,
            decorators=decorators,
            route_paths=route_paths,
            calls=unique_calls,
            detailed_calls=detailed_calls,
        )

        functions.append(
            {
                "name": node.name,
                "class_name": fn_owner_class.get(id(node)),
                "start_line": node.lineno,
                "end_line": getattr(node, "end_lineno", node.lineno),
                "args": [arg.arg for arg in node.args.args],
                "decorators": decorators,
                "route_paths": route_paths,
                "workflow_role": role,
                "calls": unique_calls,
                "detailed_calls": detailed_calls[:60],
                "artifact_literals": sorted(set(fn_artifacts)),
                "silent_except_lines": fn_silent_excepts,
                "assertion_lines": assertion_lines,
            }
        )

        chained = _find_chained_calls_in_block(node.body)
        chained_callees: set[str] = set()
        for item in chained:
            chained_callees.add(str(item["callee"]))
            suspicious_chained_calls.append({"caller": node.name, **item})

        for callee, count in call_counts.items():
            if count >= 2 and callee not in _BUILTIN_CALLS and callee not in chained_callees:
                benign_repeated_calls.append(
                    {
                        "caller": node.name,
                        "callee": callee,
                        "count": count,
                        "lines": call_lines[callee],
                        "note": "Repeated call uses independent arguments or separate control-flow paths; not flagged as a defect.",
                    }
                )

    functions.sort(key=lambda item: int(item["start_line"]))
    classes.sort(key=lambda item: int(item["start_line"]))
    return {
        "parsed": True,
        "syntax_error": None,
        "classes": classes,
        "imports": imports,
        "unused_imports": unused_imports,
        "functions": functions,
        "repeated_calls": suspicious_chained_calls,
        "benign_repeated_calls": benign_repeated_calls,
        "silent_excepts": all_silent_excepts,
        "artifact_literals": sorted(all_artifacts),
        "referenced_templates": referenced_templates,
    }


def _analyze_frontend_asset(source_text: str, file_path: str) -> dict[str, Any]:
    """Extract HTML forms/buttons, UI handlers, JS/TS module imports, and fetch/XHR endpoints."""
    forms: list[dict[str, Any]] = []
    buttons: list[dict[str, Any]] = []
    requests: list[dict[str, Any]] = []
    script_srcs: list[str] = []
    js_imports: list[dict[str, Any]] = []
    ui_handlers: list[dict[str, Any]] = []

    for line_no, line in enumerate(source_text.splitlines(), start=1):
        for form_attrs in _FORM_RE.findall(line):
            attrs = {k.lower(): v for k, v in _ATTR_RE.findall(form_attrs)}
            forms.append({"line": line_no, **attrs})
        for btn_attrs, btn_label in _BUTTON_RE.findall(line):
            attrs = {k.lower(): v for k, v in _ATTR_RE.findall(btn_attrs)}
            buttons.append({"line": line_no, "label": btn_label.strip(), **attrs})
        if "<script" in line.lower() and "src=" in line.lower():
            attrs = {k.lower(): v for k, v in _ATTR_RE.findall(line)}
            if "src" in attrs:
                script_srcs.append(attrs["src"])
        for event_name, jsx_target, attr_target in _UI_HANDLER_RE.findall(line):
            target = (jsx_target or attr_target or "").strip()
            if target:
                ui_handlers.append({"line": line_no, "event": event_name, "handler": target})

    for match in _JS_IMPORT_RE.finditer(source_text):
        line_no = source_text.count("\n", 0, match.start()) + 1
        source_mod = match.group("source").strip()
        clause = (match.group("clause") or "").strip()
        imported_syms = [
            tok
            for tok in re.findall(r"[A-Za-z_][A-Za-z0-9_]*", clause)
            if tok not in ("type", "as", "default")
        ]
        js_imports.append({"line": line_no, "module": source_mod, "symbols": imported_syms})

    # Match JS fetch/axios/XHR across multi-line options objects
    for match in _FETCH_RE.finditer(source_text):
        line_no = source_text.count("\n", 0, match.start()) + 1
        fetch_url, fetch_method, ax_method, ax_url, xhr_method, xhr_url = match.groups()
        if fetch_url:
            requests.append(
                {"line": line_no, "url": fetch_url, "method": (fetch_method or "GET").upper(), "client": "fetch"}
            )
        elif ax_url:
            requests.append(
                {"line": line_no, "url": ax_url, "method": ax_method.upper(), "client": "axios"}
            )
        elif xhr_url:
            requests.append(
                {"line": line_no, "url": xhr_url, "method": xhr_method.upper(), "client": "xhr"}
            )

    return {
        "parsed": True,
        "file_path": file_path,
        "forms": forms,
        "buttons": buttons,
        "requests": requests,
        "script_srcs": script_srcs,
        "js_imports": js_imports,
        "ui_handlers": ui_handlers,
    }


class RepositoryAnalyzerTool(BaseTool):
    """Inspects repository structure, detected languages, important files, and test files."""

    name = "analyze_repository"
    description = "Inspect repository structure, languages, manifests, and file inventory read-only."

    def execute(self, context: ToolExecutionContext, **kwargs: Any) -> ToolResult:
        summary, tree, cache_hit = get_or_build_repo_index(
            context.project_id,
            context.repo_root,
            context.settings,
        )
        all_files = _flatten_file_paths(tree.root)
        test_files = [path for path in all_files if _is_test_file(path)]
        source_files = [path for path in all_files if not _is_test_file(path)]

        return ToolResult(
            tool_name=self.name,
            success=True,
            summary=(
                f"Inspected {summary.file_count} files across {tree.total_directories} directories; "
                f"found {len(source_files)} non-test files and {len(test_files)} test files."
            ),
            data={
                "file_count": summary.file_count,
                "total_directories": tree.total_directories,
                "detected_languages": [lang.model_dump() for lang in summary.detected_languages],
                "important_files": summary.important_files,
                "source_files": source_files,
                "test_files": test_files,
                "tree_truncated": tree.truncated,
                "index_cache_hit": cache_hit,
            },
        )


class CodeSearchTool(BaseTool):
    """Searches repository source files for keywords or symbol names."""

    name = "search_code"
    description = "Search non-secret repository source files and return contextual line matches."

    def execute(self, context: ToolExecutionContext, **kwargs: Any) -> ToolResult:
        query = str(kwargs.get("query", "")).strip()
        limit = int(kwargs.get("limit", 25))
        if not query:
            return ToolResult(
                tool_name=self.name,
                success=False,
                summary="Search query was empty.",
                data={"query": "", "matches": []},
            )

        response = search_repository(
            project_id=context.project_id,
            repo_root=context.repo_root,
            query=query,
            settings=context.settings,
            limit=limit,
            context_lines=2,
        )
        return ToolResult(
            tool_name=self.name,
            success=True,
            summary=(
                f"Search for '{query}' found {response.total_matches} match(es) "
                f"across {response.files_scanned} scanned files."
            ),
            data={
                "query": query,
                "total_matches": response.total_matches,
                "files_scanned": response.files_scanned,
                "files_skipped": response.files_skipped,
                "truncated": response.truncated,
                "matches": [match.model_dump() for match in response.matches],
            },
        )


class CodeInspectionTool(BaseTool):
    """Safely inspects a file excerpt and extracts static Python AST or HTML/JS signals."""

    name = "inspect_code"
    description = "Read bounded line-numbered file content and analyze Python AST or HTML/JS signals."

    def execute(self, context: ToolExecutionContext, **kwargs: Any) -> ToolResult:
        relative_path = str(kwargs.get("file_path", "")).strip()
        start_line = int(kwargs.get("start_line", 1))
        end_line = int(kwargs.get("end_line", 250))

        try:
            excerpt = read_safe_file_excerpt(
                project_id=context.project_id,
                repo_root=context.repo_root,
                relative_path=relative_path,
                settings=context.settings,
                start_line=start_line,
                end_line=end_line,
            )
        except RepositoryPathError as exc:
            return ToolResult(
                tool_name=self.name,
                success=False,
                summary=exc.message,
                file_path=relative_path or None,
                data={"error": exc.message},
            )

        ast_info: dict[str, Any] = {
            "parsed": False,
            "classes": [],
            "imports": [],
            "unused_imports": [],
            "functions": [],
            "repeated_calls": [],
            "benign_repeated_calls": [],
            "silent_excepts": [],
            "artifact_literals": [],
            "referenced_templates": [],
        }
        frontend_info: dict[str, Any] = {"parsed": False}
        suffix = Path(excerpt.file_path).suffix.lower()

        try:
            safe_target = resolve_safe_repo_path(context.repo_root, excerpt.file_path)
            raw_source = safe_target.read_text(encoding="utf-8", errors="replace")
            if suffix == ".py":
                ast_info = _analyze_python_ast(raw_source, file_path=excerpt.file_path)
            elif suffix in (".html", ".htm", ".js", ".ts", ".jsx", ".tsx"):
                frontend_info = _analyze_frontend_asset(raw_source, file_path=excerpt.file_path)
        except (RepositoryPathError, OSError):
            pass

        return ToolResult(
            tool_name=self.name,
            success=True,
            summary=(
                f"Inspected {excerpt.file_path} (lines {excerpt.start_line}-{excerpt.end_line} "
                f"of {excerpt.total_lines})."
            ),
            file_path=excerpt.file_path,
            data={
                "file_path": excerpt.file_path,
                "language": excerpt.language,
                "total_lines": excerpt.total_lines,
                "start_line": excerpt.start_line,
                "end_line": excerpt.end_line,
                "lines": [line.model_dump() for line in excerpt.lines],
                "ast": ast_info,
                "frontend_signals": frontend_info,
            },
        )


def create_default_tool_registry() -> ToolRegistry:
    """Create the default read-only investigation tool registry."""
    registry = ToolRegistry()
    registry.register(RepositoryAnalyzerTool())
    registry.register(CodeSearchTool())
    registry.register(CodeInspectionTool())
    return registry
