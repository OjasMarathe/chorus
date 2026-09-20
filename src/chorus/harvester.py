"""L1 — AST call-site harvester + symbolic feature extractor.

Walks every .py file under a corpus root, finds every call to the target function,
and emits a CallSiteFeatures record per call. Purely deterministic — no LLM, no
runtime execution.

The feature set is intentionally narrow (per design discipline rule #3):
  - pre-call guards in the enclosing scope
  - try/except context around the call
  - how the return value is consumed
  - lightweight argument-type inference (literal? annotated?)
  - mutability cues

We use the stdlib ``ast`` for traversal because it's fast and well-understood. For richer
context (location of guards in the same scope) we keep a per-function visitor that
buffers the statements leading up to each call.
"""
from __future__ import annotations

import ast
from dataclasses import dataclass
from pathlib import Path

from .types import CallSiteFeatures


# Stdlib builtins / common known-mutating method names — used in mutability cue detection.
_MUTATING_METHODS = {"append", "extend", "pop", "remove", "clear", "update", "sort", "reverse", "insert", "add", "discard"}


@dataclass(frozen=True)
class TargetSpec:
    """A (possibly module-qualified) function to harvest call sites for.

    - ``TargetSpec("groupby", "itertools")`` → import-aware matching: only ``groupby(...)``
      in files that ``from itertools import groupby`` (honoring ``as`` aliases), or
      ``it.groupby(...)`` where ``import itertools as it``. This avoids false positives
      like ``pandas`` ``df.groupby(...)``.
    - ``TargetSpec("groupby", None)`` → name-only mode (legacy): bare ``groupby(...)`` plus
      ANY attribute call ``x.groupby(...)``. Kept for backward compatibility and synthetic
      corpora where imports are trivial.
    """
    name: str
    module: str | None = None

    @classmethod
    def parse(cls, spec: str | "TargetSpec") -> "TargetSpec":
        if isinstance(spec, TargetSpec):
            return spec
        if "." in spec:
            mod, _, nm = spec.rpartition(".")
            return cls(name=nm, module=mod)
        return cls(name=spec, module=None)

    @property
    def qualified(self) -> str:
        return f"{self.module}.{self.name}" if self.module else self.name


def _resolve_target_aliases(tree: ast.AST, target: TargetSpec) -> tuple[set[str], set[str] | None]:
    """Resolve, for a single parsed file, how the target can be referred to.

    Returns ``(bare_names, module_aliases)``:
      - ``bare_names``: identifiers that, called as ``f(...)``, mean the target.
      - ``module_aliases``: identifiers ``M`` such that ``M.name(...)`` means the target.
        A value of ``None`` is the name-only sentinel: match ANY attribute whose final
        component equals ``target.name`` (legacy behavior).
    """
    if target.module is None:
        # Name-only mode: bare name + any attribute with this name.
        return {target.name}, None

    bare: set[str] = set()
    module_aliases: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            # from itertools import groupby [as gb]
            if node.module == target.module:
                for alias in node.names:
                    if alias.name == target.name:
                        bare.add(alias.asname or alias.name)
        elif isinstance(node, ast.Import):
            # import itertools [as it]
            for alias in node.names:
                if alias.name == target.module:
                    module_aliases.add(alias.asname or alias.name)
    return bare, module_aliases


def _call_matches(node: ast.Call, bare_names: set[str], module_aliases: set[str] | None, target_name: str) -> bool:
    """True iff this call node invokes the target, given resolved aliases for the file."""
    fn = node.func
    if isinstance(fn, ast.Name):
        return fn.id in bare_names
    if isinstance(fn, ast.Attribute):
        if module_aliases is None:
            # Name-only/legacy: any attribute whose final component matches.
            return fn.attr == target_name
        # Module-qualified: M.name(...) where M is a resolved module alias (single-level).
        return fn.attr == target_name and isinstance(fn.value, ast.Name) and fn.value.id in module_aliases
    return False


def _stringify(node: ast.AST) -> str:
    """Best-effort source-like repr for a small AST fragment, used in guard summaries."""
    try:
        return ast.unparse(node)
    except Exception:
        return f"<{type(node).__name__}>"


# Guard idioms expressed as calls rather than as syntactic tests. `bool(m)` appears in
# short-circuits like `bool(m) and m.group(1)`; the unittest assertions appear in test
# code, where they abort the test before the dereference is reached. Both were found by
# manually triaging flagged sites -- see Section V-C.
_TRUTHINESS_CALLS = {"bool"}
_ASSERTION_METHODS = {"assertIsNotNone", "assertTrue", "assertIsNot", "assert_is_not_none"}


def _is_truthiness_call(call: ast.Call, node: ast.AST) -> bool:
    """True when `call` checks `node` for truthiness/non-None-ness."""
    if node not in call.args:
        return False
    fn = call.func
    if isinstance(fn, ast.Name) and fn.id in _TRUTHINESS_CALLS:
        return True
    if isinstance(fn, ast.Attribute) and fn.attr in _ASSERTION_METHODS:
        return True
    return False


class _PerFunctionCollector(ast.NodeVisitor):
    """Walks one function body and collects calls to the target + their context.

    The visitor maintains:
      - a stack of try-block contexts (for exception-handling features)
      - a stack of with-block contexts (for mutability cues)
      - a running list of *preceding* statements at each scope level (for guards)
    """

    def __init__(self, target_name: str, file_path: str, enclosing_function: str | None,
                 bare_names: set[str], module_aliases: set[str] | None,
                 scope_node: ast.AST | None = None):
        super().__init__()
        self.target_name = target_name
        self.bare_names = bare_names
        self.module_aliases = module_aliases
        self.file_path = file_path
        self.enclosing_function = enclosing_function
        self.scope_node = scope_node  # enclosing FunctionDef/Module — for variable-usage scan
        self.sites: list[CallSiteFeatures] = []

        # Context stacks.
        self._try_stack: list[ast.Try] = []
        self._with_stack: list[ast.With | ast.AsyncWith] = []
        # `preceding_stmts` is the list of statements in the current block that occurred
        # textually before the current statement. We update it as we traverse a body.
        self._preceding_stmts: list[ast.stmt] = []

    # --- helpers ---------------------------------------------------------

    @staticmethod
    def _guards_from_preceding(stmts: list[ast.stmt]) -> list[str]:
        """Return short string summaries of plausible pre-call evidence.

        We collect three kinds of preceding statements that constrain or characterize
        the call's arguments:
          - ``assert <expr>``: explicit precondition
          - ``if <test>: ...``: conditional dispatch (the test is a proxy for guard)
          - ``<name> = <expr>``: assignment to a local — the rhs tells us what was
            computed for the argument (e.g. ``xs = sorted(raw)``)
        """
        guards: list[str] = []
        for s in stmts:
            if isinstance(s, ast.Assert):
                guards.append(f"assert {_stringify(s.test)}")
            elif isinstance(s, ast.If):
                guards.append(f"if {_stringify(s.test)}")
            elif isinstance(s, ast.Assign):
                # Record up to the first 80 chars of the assignment for context.
                try:
                    rendered = _stringify(s)
                except Exception:
                    rendered = "<assign>"
                guards.append(rendered[:80])
        # Truncate to the most recent few for readability.
        return guards[-8:]

    @staticmethod
    def _classify_return_usage(parent: ast.AST) -> dict:
        """Given the parent AST node of a Call (the immediate consumer), classify usage."""
        out: dict = {
            "used_as_iterable": False,
            "subscripted": False,
            "attribute_accessed": [],
            "coerced_to": [],
            "compared_to_none": False,
            "awaited": False,
            "unused": False,
        }
        if parent is None:
            out["unused"] = True
            return out
        if isinstance(parent, ast.Expr):
            out["unused"] = True
        elif isinstance(parent, ast.Subscript):
            out["subscripted"] = True
        elif isinstance(parent, ast.Attribute):
            out["attribute_accessed"].append(f".{parent.attr}")
        elif isinstance(parent, (ast.For, ast.AsyncFor, ast.While)):
            out["used_as_iterable"] = True
        elif isinstance(parent, ast.comprehension):
            out["used_as_iterable"] = True
        elif isinstance(parent, ast.GeneratorExp):
            out["used_as_iterable"] = True
        elif isinstance(parent, ast.Call) and isinstance(parent.func, ast.Name) and parent.func.id in {"list", "tuple", "set", "dict", "iter", "next", "len", "sum", "min", "max", "any", "all", "sorted"}:
            out["used_as_iterable"] = parent.func.id in {"list", "tuple", "set", "iter", "sorted", "sum", "any", "all", "min", "max"}
            if parent.func.id in {"list", "tuple", "set", "dict", "str", "int", "bool", "float"}:
                out["coerced_to"].append(parent.func.id)
        elif isinstance(parent, ast.Compare):
            for cmp in parent.comparators:
                if isinstance(cmp, ast.Constant) and cmp.value is None:
                    out["compared_to_none"] = True
        elif isinstance(parent, ast.Await):
            out["awaited"] = True
        return out

    @staticmethod
    def _arg_features(args: list[ast.expr]) -> tuple[list[str | None], list[bool]]:
        """Lightweight per-arg features. NOT full type inference."""
        types: list[str | None] = []
        is_literal: list[bool] = []
        for a in args:
            if isinstance(a, ast.Constant):
                types.append(type(a.value).__name__)
                is_literal.append(True)
            elif isinstance(a, ast.List):
                types.append("list")
                is_literal.append(False)
            elif isinstance(a, ast.Dict):
                types.append("dict")
                is_literal.append(False)
            elif isinstance(a, ast.Tuple):
                types.append("tuple")
                is_literal.append(False)
            elif isinstance(a, ast.Set):
                types.append("set")
                is_literal.append(False)
            elif isinstance(a, ast.Call):
                # If the arg is itself a call, the called name is a soft type hint.
                fn = a.func
                if isinstance(fn, ast.Name):
                    types.append(fn.id)
                elif isinstance(fn, ast.Attribute):
                    types.append(fn.attr)
                else:
                    types.append(None)
                is_literal.append(False)
            else:
                types.append(None)
                is_literal.append(False)
        return types, is_literal

    @staticmethod
    def _caller_mutates_return(parent_chain: list[ast.AST]) -> bool:
        """Heuristic: somewhere in the parent chain, the return is followed by a mutating method."""
        for n in parent_chain:
            if isinstance(n, ast.Attribute) and n.attr in _MUTATING_METHODS:
                return True
        return False

    @staticmethod
    def _assigned_var_name(immediate_parent: ast.AST | None) -> str | None:
        """If the call is the RHS of ``x = <call>`` (or ``x: T = <call>``), return ``x``."""
        if isinstance(immediate_parent, ast.Assign):
            if len(immediate_parent.targets) == 1 and isinstance(immediate_parent.targets[0], ast.Name):
                return immediate_parent.targets[0].id
        if isinstance(immediate_parent, ast.AnnAssign) and isinstance(immediate_parent.target, ast.Name):
            return immediate_parent.target.id
        return None

    def _scan_variable_usage(self, var_name: str, after_lineno: int) -> dict:
        """Bounded intra-scope analysis: how is ``var_name`` used after the call?

        This is NOT full dataflow. We scan the enclosing scope for Load occurrences of the
        exact name appearing on a later line, and classify the immediate parent. It captures
        the overwhelmingly common pattern ``m = re.match(...); if m: ... m.group()`` that
        direct-chain detection misses. We stop at a re-assignment of the same name (the
        variable no longer refers to our call's result).
        """
        usage = {
            "compared_to_none": False,
            "attribute_accessed": [],
            "subscripted": False,
            "truthiness_checked": False,
        }
        if self.scope_node is None:
            return usage

        # Find the line of the first re-binding of var_name after the call (scope end otherwise).
        rebind_line = float("inf")
        for n in ast.walk(self.scope_node):
            if isinstance(n, ast.Assign):
                for t in n.targets:
                    if isinstance(t, ast.Name) and t.id == var_name and getattr(n, "lineno", 0) > after_lineno:
                        rebind_line = min(rebind_line, n.lineno)

        def visit(node: ast.AST, parent: ast.AST | None) -> None:
            if isinstance(node, ast.Name) and node.id == var_name and isinstance(node.ctx, ast.Load):
                ln = getattr(node, "lineno", 0)
                if after_lineno < ln < rebind_line:
                    if isinstance(parent, ast.Attribute):
                        usage["attribute_accessed"].append(f".{parent.attr}")
                    elif isinstance(parent, ast.Subscript):
                        usage["subscripted"] = True
                    elif isinstance(parent, ast.Compare):
                        for cmp in parent.comparators:
                            if isinstance(cmp, ast.Constant) and cmp.value is None:
                                usage["compared_to_none"] = True
                    elif isinstance(parent, ast.Call) and _is_truthiness_call(parent, node):
                        # Two guard idioms the triage in evals/runs/real/labeling/
                        # surfaced, both of which were being scored as "unguarded":
                        #   bool(m) and m.group(1)          -- short-circuit via bool()
                        #   self.assertIsNotNone(m)         -- unittest assertion
                        usage["truthiness_checked"] = True
                    elif (isinstance(parent, (ast.If, ast.While, ast.IfExp, ast.Assert))
                          and getattr(parent, "test", None) is node):
                        # ast.Assert belongs here: `m = re.match(...); assert m; m.group()`
                        # is a real None-guard, and omitting it made Chorus report guarded
                        # sites as unguarded. Found by the manual triage in
                        # evals/runs/real/labeling/ -- see Section V-C.
                        usage["truthiness_checked"] = True
                    elif isinstance(parent, ast.BoolOp) or isinstance(parent, ast.UnaryOp):
                        usage["truthiness_checked"] = True
            for child in ast.iter_child_nodes(node):
                visit(child, node)

        visit(self.scope_node, None)
        return usage

    # --- main visitor ---------------------------------------------------

    def _walk_block(self, stmts: list[ast.stmt]) -> None:
        """Walk a list of statements in order, maintaining preceding_stmts."""
        prev_preceding = self._preceding_stmts
        self._preceding_stmts = []
        for s in stmts:
            self._visit_stmt(s)
            self._preceding_stmts.append(s)
        self._preceding_stmts = prev_preceding

    def _visit_stmt(self, s: ast.stmt) -> None:
        # 1) NESTED FUNCTION / CLASS DEFINITIONS — skip entirely. They are walked separately
        # by harvest_file with their own enclosing_function set correctly.
        if isinstance(s, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            return

        # 2) COMPOUND STATEMENTS — scan the "header" expressions (test/iter/items) for
        # target calls in the CURRENT scope (so preceding_stmts and try/with stacks
        # apply), then descend into the body with a fresh preceding_stmts.
        if isinstance(s, ast.Try):
            self._try_stack.append(s)
            self._walk_block(s.body)
            self._try_stack.pop()
            for h in s.handlers:
                self._walk_block(h.body)
            if s.finalbody:
                self._walk_block(s.finalbody)
            if s.orelse:
                self._walk_block(s.orelse)
            return

        if isinstance(s, (ast.With, ast.AsyncWith)):
            # Scan the context-manager exprs for calls; they're in the current scope.
            for item in s.items:
                self._scan_for_target_calls(item.context_expr)
            self._with_stack.append(s)
            self._walk_block(s.body)
            self._with_stack.pop()
            return

        if isinstance(s, ast.If):
            self._scan_for_target_calls(s.test, initial_parents=[s])
            self._walk_block(s.body)
            self._walk_block(s.orelse)
            return

        if isinstance(s, (ast.For, ast.AsyncFor)):
            # The call commonly lives in `iter`, e.g. `for k, g in groupby(xs):`
            self._scan_for_target_calls(s.iter, initial_parents=[s])
            self._walk_block(s.body)
            self._walk_block(s.orelse)
            return

        if isinstance(s, ast.While):
            self._scan_for_target_calls(s.test, initial_parents=[s])
            self._walk_block(s.body)
            self._walk_block(s.orelse)
            return

        # 3) SIMPLE STATEMENTS — scan the whole subtree for target calls.
        self._scan_for_target_calls(s)

    def _scan_for_target_calls(self, root: ast.AST, initial_parents: list[ast.AST] | None = None) -> None:
        """Walk an AST subtree, recording every target call we find with current context.

        ``initial_parents`` lets the caller seed the parent chain — necessary when scanning
        the "header" of a compound statement (For.iter, If.test, etc.) so the surrounding
        statement type appears in the parent chain for return-usage classification.
        """
        def walk(node: ast.AST, parents: list[ast.AST]) -> None:
            if isinstance(node, ast.Call) and _call_matches(node, self.bare_names, self.module_aliases, self.target_name):
                self._record(node, parents)
            for child in ast.iter_child_nodes(node):
                walk(child, parents + [node])
        walk(root, list(initial_parents) if initial_parents else [])

    def _record(self, call: ast.Call, parents: list[ast.AST]) -> None:
        # Return-usage classification uses the immediate parent (direct-chain usage).
        immediate_parent = parents[-1] if parents else None
        usage = self._classify_return_usage(immediate_parent)

        # If the result is assigned to a variable, scan how that variable is used later in
        # the enclosing scope (the common `m = re.match(...); if m: m.group()` pattern that
        # direct-chain detection misses). Merge those flags in.
        var_name = self._assigned_var_name(immediate_parent)
        if var_name is not None:
            vu = self._scan_variable_usage(var_name, getattr(call, "lineno", 0))
            if vu["compared_to_none"] or vu["truthiness_checked"]:
                usage["compared_to_none"] = True
            if vu["attribute_accessed"]:
                usage["attribute_accessed"] = list(usage["attribute_accessed"]) + vu["attribute_accessed"]
            if vu["subscripted"]:
                usage["subscripted"] = True
            # An assigned result that is later used is not "unused".
            if vu["attribute_accessed"] or vu["subscripted"] or vu["compared_to_none"] or vu["truthiness_checked"]:
                usage["unused"] = False

        types, is_literal = self._arg_features(call.args)

        in_try = bool(self._try_stack)
        caught: list[str] = []
        raises_in_except = False
        if in_try:
            for h in self._try_stack[-1].handlers:
                if h.type is None:
                    caught.append("Exception")
                else:
                    caught.append(_stringify(h.type))
                # Walk the handler body for a bare `raise`
                for n in ast.walk(h):
                    if isinstance(n, ast.Raise):
                        raises_in_except = True
                        break

        site = CallSiteFeatures(
            file_path=self.file_path,
            line_number=getattr(call, "lineno", 0),
            enclosing_function=self.enclosing_function,
            pre_call_guards=self._guards_from_preceding(self._preceding_stmts),
            in_try_block=in_try,
            caught_exceptions=caught,
            raises_in_except=raises_in_except,
            return_used_as_iterable=usage["used_as_iterable"],
            return_subscripted=usage["subscripted"],
            return_attribute_accessed=usage["attribute_accessed"],
            return_coerced_to=usage["coerced_to"],
            return_compared_to_none=usage["compared_to_none"],
            return_awaited=usage["awaited"],
            return_unused=usage["unused"],
            arg_count=len(call.args),
            arg_types_inferred=types,
            arg_is_literal=is_literal,
            inside_with_block=bool(self._with_stack),
            caller_mutates_return=self._caller_mutates_return(parents),
        )
        self.sites.append(site)

    def visit(self, node: ast.AST) -> None:
        # Entry point: a single FunctionDef / AsyncFunctionDef body.
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            self._walk_block(node.body)
        else:
            # Module-level walk: walk the top-level statements directly.
            if isinstance(node, ast.Module):
                self._walk_block(node.body)


def harvest_file(file_path: Path, target: str | TargetSpec) -> list[CallSiteFeatures]:
    """Parse one file and return all call sites of ``target`` within it.

    ``target`` may be a plain name (legacy name-only matching) or a ``TargetSpec`` /
    dotted string like ``"itertools.groupby"`` (import-aware matching).

    Strategy: walk the module body at module scope (skipping nested defs); separately
    walk each function/method/class definition with its own visitor. This guarantees
    every call is recorded exactly once with the correct enclosing_function.
    """
    import warnings

    spec = TargetSpec.parse(target)
    try:
        source = file_path.read_text(encoding="utf-8", errors="replace")
        with warnings.catch_warnings():
            # Real-world source often contains invalid escape sequences etc. that make
            # ast.parse emit SyntaxWarning. We're only reading structure, so silence it.
            warnings.simplefilter("ignore")
            tree = ast.parse(source)
    except (SyntaxError, ValueError):
        return []

    bare_names, module_aliases = _resolve_target_aliases(tree, spec)
    # Import-aware short-circuit: if the file never imports the target, there is nothing
    # to match (in module-qualified mode). This is both a correctness guard and a speedup.
    if spec.module is not None and not bare_names and not module_aliases:
        return []

    out: list[CallSiteFeatures] = []

    # Module-scope walk (skips nested defs via _visit_stmt's first branch).
    module_visitor = _PerFunctionCollector(
        spec.name, str(file_path), enclosing_function=None,
        bare_names=bare_names, module_aliases=module_aliases, scope_node=tree,
    )
    module_visitor.visit(tree)
    out.extend(module_visitor.sites)

    # Walk every function/method definition separately.
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            fn_visitor = _PerFunctionCollector(
                spec.name, str(file_path), enclosing_function=node.name,
                bare_names=bare_names, module_aliases=module_aliases, scope_node=node,
            )
            fn_visitor.visit(node)
            out.extend(fn_visitor.sites)

    return out


def harvest_corpus(corpus_root: Path, target: str | TargetSpec) -> list[CallSiteFeatures]:
    """Walk every .py file under ``corpus_root`` and collect call sites of the target."""
    sites: list[CallSiteFeatures] = []
    for path in corpus_root.rglob("*.py"):
        # Skip cache and venv directories.
        if any(p in path.parts for p in ("__pycache__", ".venv", "venv", ".git", "site-packages", "node_modules")):
            continue
        sites.extend(harvest_file(path, target))
    return sites
