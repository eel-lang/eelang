import ast
import contextlib
import functools
import io
import pathlib
import shutil
import subprocess
import sys
import tempfile
import types

from eel.cell import parse_cell
from eel.frontend import snake_case

_ATOM_CACHE: dict[tuple[str, str], "Atom"] = {}


class Atom:
    __slots__ = ("name", "spelling")

    def __init__(self, spelling: str, name: str | None = None):
        self.spelling = spelling
        self.name = snake_case(spelling) if name is None else name

    def __eq__(self, other):
        return isinstance(other, Atom) and self.name == other.name

    def __hash__(self):
        return hash(("eel_atom", self.name))

    def __bool__(self):
        return self.name not in ("false", "nil")

    def __str__(self):
        return self.spelling

    def __repr__(self):
        return self.spelling


def _atom(spelling: str, name: str | None = None) -> Atom:
    nm = snake_case(spelling) if name is None else name
    key = (nm, spelling)
    found = _ATOM_CACHE.get(key)
    if found is None:
        found = Atom(spelling, nm)
        _ATOM_CACHE[key] = found
    return found


class _Atoms:
    def __getattr__(self, attr: str) -> Atom:
        if attr == "True":
            return _atom("True", "true")
        if attr == "False":
            return _atom("False", "false")
        if attr == "None":
            return _atom("None", "nil")
        return _atom(attr)


atoms = _Atoms()


class OracleShimError(Exception):
    pass


def _atom_for_name(name: str) -> ast.Attribute:
    return ast.Attribute(value=ast.Name(id="atoms", ctx=ast.Load()), attr=name, ctx=ast.Load())


def _atom_for_const(value) -> ast.Attribute:
    attr = "True" if value is True else "False" if value is False else "None"
    return _atom_for_name(attr)


def _term_key(v):
    if isinstance(v, bool):
        return (2, "true" if v else "false")
    if isinstance(v, (int, float)):
        return (1, v)
    if isinstance(v, Atom):
        return (2, v.name)
    if isinstance(v, tuple):
        return (7, len(v), tuple(_term_key(x) for x in v))
    if isinstance(v, dict):
        return (8, len(v))
    if isinstance(v, list):
        if not v:
            return (9,)
        return (10, tuple(_term_key(x) for x in v))
    if isinstance(v, str):
        return (11, v.encode("utf-8"))
    raise TypeError(f"unsupported oracle value {type(v).__name__}")


def _term_cmp(a, b) -> int:
    ka, kb = _term_key(a), _term_key(b)
    if ka < kb:
        return -1
    if ka > kb:
        return 1
    return 0


def _g_bool_atom(b: bool) -> Atom:
    return _atom("True", "true") if b else _atom("False", "false")


def _g_lt(a, b) -> Atom:
    return _g_bool_atom(_term_cmp(a, b) < 0)


def _g_le(a, b) -> Atom:
    return _g_bool_atom(_term_cmp(a, b) <= 0)


def _g_gt(a, b) -> Atom:
    return _g_bool_atom(_term_cmp(a, b) > 0)


def _g_ge(a, b) -> Atom:
    return _g_bool_atom(_term_cmp(a, b) >= 0)


def _g_eq(a, b) -> Atom:
    return _g_bool_atom(a == b)


def _g_ne(a, b) -> Atom:
    return _g_bool_atom(a != b)


def _g_truth(v) -> bool:
    return bool(v)


def _eval_guard(fn) -> bool:
    try:
        return bool(fn())
    except Exception:
        return False


def _iter(v):
    if isinstance(v, dict):
        return sorted(v.keys(), key=_term_key)
    return v


def eel_repr(v) -> str:
    if isinstance(v, Atom):
        return v.spelling
    if isinstance(v, str):
        return repr(v)
    if isinstance(v, bool):
        return "True" if v else "False"
    if isinstance(v, int):
        return str(v)
    if isinstance(v, list):
        return "[" + ", ".join(eel_repr(x) for x in v) + "]"
    if isinstance(v, tuple):
        if len(v) == 0:
            return "()"
        if len(v) == 1:
            return "(" + eel_repr(v[0]) + ",)"
        return "(" + ", ".join(eel_repr(x) for x in v) + ")"
    if isinstance(v, dict):
        items = sorted(v.items(), key=lambda kv: _term_key(kv[0]))
        return "{" + ", ".join(f"{eel_repr(k)}: {eel_repr(val)}" for k, val in items) + "}"
    return repr(v)


def eel_str(v) -> str:
    if isinstance(v, str) and not isinstance(v, Atom):
        return v
    return eel_repr(v)


def eel_print(x):
    sys.stdout.write(eel_str(x) + "\n")
    return None


def eel_zip(*colls):
    return [tuple(t) for t in zip(*[_iter(c) for c in colls])]


def eel_enumerate(c, start=0):
    return list(enumerate(_iter(c), start))


def eel_map(f, c):
    return [f(x) for x in _iter(c)]


def eel_filter(f, c):
    no_pred = f is None or (isinstance(f, Atom) and f.name == "nil")
    return [x for x in _iter(c) if (_g_truth(x) if no_pred else _g_truth(f(x)))]


def eel_reduce(f, c, *init):
    return functools.reduce(f, list(_iter(c)), *init)


def eel_range(*args):
    return list(range(*args))


def _shim_lists_map(f, xs):
    if not isinstance(xs, list):
        raise TypeError("lists:map expects a list")
    return [f(x) for x in xs]


MODULE_SHIMS = {
    "Lists": {"map": _shim_lists_map},
}


def _make_module_shims() -> dict:
    return {name: types.SimpleNamespace(**funcs) for name, funcs in MODULE_SHIMS.items()}


GCALL = {ast.Lt: "_g_lt", ast.LtE: "_g_le", ast.Gt: "_g_gt", ast.GtE: "_g_ge", ast.Eq: "_g_eq", ast.NotEq: "_g_ne"}


class _FrameLocals:
    def __getattr__(self, name: str):
        return sys._getframe(1).f_locals[name]


_flocals = _FrameLocals()


def _store_names(target: ast.AST) -> set[str]:
    out = set()
    for n in ast.walk(target):
        if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store):
            out.add(n.id)
    return out


def _params_of(args: ast.arguments) -> set[str]:
    return {a.arg for a in list(args.posonlyargs) + list(args.args) + list(args.kwonlyargs) if a.arg}


class OracleTransformer(ast.NodeTransformer):
    def __init__(self):
        super().__init__()
        self.bound_stack: list[set[str]] = [set()]

    def _visible_bound(self) -> set[str]:
        out: set[str] = set()
        for s in self.bound_stack:
            out |= s
        return out

    def visit_ImportFrom(self, node: ast.ImportFrom):
        if node.level or node.module not in MODULE_SHIMS:
            raise OracleShimError(f"unsupported ImportFrom module {node.module!r} for oracle")
        out = []
        funcs = MODULE_SHIMS[node.module]
        cur_bound = self.bound_stack[-1]
        for alias in node.names:
            if alias.name not in funcs:
                raise OracleShimError(f"missing oracle shim for {node.module}.{alias.name}")
            local_name = alias.asname or alias.name
            target = ast.Name(id=local_name, ctx=ast.Store())
            value = ast.Attribute(value=ast.Name(id=node.module, ctx=ast.Load()), attr=alias.name, ctx=ast.Load())
            assign = ast.Assign(targets=[target], value=value)
            ast.copy_location(assign, node)
            cur_bound.add(local_name)
            out.append(assign)
        return out

    def visit_Import(self, node: ast.Import):
        raise OracleShimError("`import X` is not supported in eel; use from Module import func")

    def visit_FunctionDef(self, node: ast.FunctionDef):
        self.bound_stack[-1].add(node.name)
        for dec in node.decorator_list:
            self.visit(dec)
        new_scope = _params_of(node.args)
        self.bound_stack.append(new_scope)
        node.body = [self.visit(s) for s in node.body]
        self.bound_stack.pop()
        return node

    def visit_Lambda(self, node: ast.Lambda):
        new_scope = _params_of(node.args)
        self.bound_stack.append(new_scope)
        node.body = self.visit(node.body)
        self.bound_stack.pop()
        return node

    def visit_Assign(self, node: ast.Assign):
        if len(node.targets) != 1:
            raise OracleShimError("chained assignment not supported in eel")
        node.value = self.visit(node.value)
        target = node.targets[0]
        if isinstance(target, ast.Name):
            target.ctx = ast.Store()
            self.bound_stack[-1].add(target.id)
            return node
        bound_set = self._visible_bound()
        pat = self._expr_to_pat(target, bound_set)
        m = ast.Match(
            subject=node.value,
            cases=[ast.match_case(pattern=pat, guard=None, body=[ast.Pass()])],
        )
        ast.copy_location(m, node)
        ast.fix_missing_locations(m)
        return m

    def visit_If(self, node: ast.If):
        node.test = self.visit(node.test)
        before = self._visible_bound()
        base_set = self.bound_stack[-1]
        branch_results = []
        b_copy = set(base_set)
        self.bound_stack[-1] = b_copy
        node.body = [self.visit(s) for s in node.body]
        branch_results.append(set(self._visible_bound()))
        if node.orelse:
            e_copy = set(base_set)
            self.bound_stack[-1] = e_copy
            node.orelse = [self.visit(s) for s in node.orelse]
            branch_results.append(set(self._visible_bound()))
        else:
            branch_results.append(before)
        self.bound_stack[-1] = base_set
        merged = branch_results[0]
        for r in branch_results[1:]:
            merged &= r
        self.bound_stack[-1].clear()
        self.bound_stack[-1].update(merged)
        return node

    def visit_Constant(self, node: ast.Constant):
        if node.value is True or node.value is False or node.value is None:
            out = _atom_for_const(node.value)
            ast.copy_location(out, node)
            return out
        return node

    def visit_Name(self, node: ast.Name):
        if isinstance(node.ctx, ast.Load) and node.id[:1].isupper() and node.id != "Timeout" and node.id not in MODULE_SHIMS:
            out = _atom_for_name(node.id)
            ast.copy_location(out, node)
            return out
        return node

    def visit_Attribute(self, node: ast.Attribute):
        if isinstance(node.value, ast.Name) and node.value.id == "__eel_key__":
            out = _atom_for_name(node.attr)
            ast.copy_location(out, node)
            return out
        return self.generic_visit(node)

    def _expr_to_pat(self, target: ast.AST, bound: set[str]) -> ast.AST:
        if isinstance(target, ast.Name):
            name = target.id
            if name == "_":
                return ast.MatchAs(pattern=None, name=None)
            if name[:1].isupper():
                out = ast.MatchValue(value=_atom_for_name(name))
            elif name in bound:
                out = ast.MatchValue(value=ast.Attribute(value=ast.Name(id="_flocals", ctx=ast.Load()), attr=name, ctx=ast.Load()))
            else:
                bound.add(name)
                return ast.MatchAs(pattern=None, name=name)
            ast.copy_location(out, target)
            return out
        if isinstance(target, ast.Starred):
            name = target.value.id if isinstance(target.value, ast.Name) else None
            if name and name != "_":
                bound.add(name)
            return ast.MatchStar(pattern=None, name=name)
        if isinstance(target, ast.Dict):
            keys = [self.visit(k) for k in target.keys if k is not None]
            vals = [self._expr_to_pat(v, bound) for k, v in zip(target.keys, target.values) if k is not None]
            return ast.MatchMapping(keys=keys, patterns=vals, rest=None)
        if isinstance(target, (ast.Tuple, ast.List)):
            return ast.MatchSequence(patterns=[self._expr_to_pat(e, bound) for e in target.elts])
        if isinstance(target, ast.Constant):
            return ast.MatchValue(value=self.visit(target))
        raise OracleShimError(f"unsupported assignment target {type(target).__name__}")

    def _visit_pattern(self, pat: ast.AST, bound: set[str]) -> ast.AST:
        if isinstance(pat, ast.MatchAs):
            if pat.pattern is not None:
                raise OracleShimError("as-pattern is not supported in eel")
            name = pat.name
            if name is None or name == "_":
                return ast.MatchAs(pattern=None, name=None)
            if name[:1].isupper():
                out = ast.MatchValue(value=_atom_for_name(name))
            elif name in bound:
                out = ast.MatchValue(value=ast.Attribute(value=ast.Name(id="_flocals", ctx=ast.Load()), attr=name, ctx=ast.Load()))
            else:
                bound.add(name)
                return ast.MatchAs(pattern=None, name=name)
            ast.copy_location(out, pat)
            return out
        if isinstance(pat, ast.MatchStar):
            name = pat.name
            if name is None or name == "_":
                return ast.MatchStar(pattern=None, name=None)
            if name in bound:
                out = ast.MatchValue(value=ast.Attribute(value=ast.Name(id="_flocals", ctx=ast.Load()), attr=name, ctx=ast.Load()))
                ast.copy_location(out, pat)
                return out
            bound.add(name)
            return ast.MatchStar(pattern=None, name=name)
        if isinstance(pat, ast.MatchOr):
            vis = []
            after_sets = []
            for alt in pat.patterns:
                ab = set(bound)
                vis.append(self._visit_pattern(alt, ab))
                after_sets.append(ab)
            common_new = set(after_sets[0]) - bound
            for ab in after_sets[1:]:
                common_new &= (ab - bound)
            bound |= common_new
            return ast.MatchOr(patterns=vis)
        if isinstance(pat, ast.MatchSequence):
            return ast.MatchSequence(patterns=[self._visit_pattern(p, bound) for p in pat.patterns])
        if isinstance(pat, ast.MatchMapping):
            keys = [self.visit(k) for k in pat.keys]
            vals = [self._visit_pattern(v, bound) for v in pat.patterns]
            return ast.MatchMapping(keys=keys, patterns=vals, rest=None)
        if isinstance(pat, ast.MatchSingleton):
            out = ast.MatchValue(value=_atom_for_const(pat.value))
            ast.copy_location(out, pat)
            return out
        if isinstance(pat, ast.MatchValue):
            return ast.MatchValue(value=self.visit(pat.value))
        if isinstance(pat, ast.MatchClass):
            cls = self.visit(pat.cls) if isinstance(pat.cls, ast.Attribute) else pat.cls
            return ast.MatchClass(
                cls=cls,
                patterns=[self._visit_pattern(p, bound) for p in pat.patterns],
                kwd_attrs=list(pat.kwd_attrs),
                kwd_patterns=[self._visit_pattern(p, bound) for p in pat.kwd_patterns],
            )
        raise OracleShimError(f"unsupported pattern node {type(pat).__name__}")

    def visit_ListComp(self, node: ast.ListComp):
        return self._comp(node, kind="list")

    def visit_DictComp(self, node: ast.DictComp):
        return self._comp(node, kind="dict")

    def _comp(self, node, kind: str):
        saved_bound = self.bound_stack[-1]
        comp_bound = set(saved_bound)
        self.bound_stack.append(comp_bound)
        for gen in node.generators:
            t_names = _store_names(gen.target)
            gen.target = self.visit(gen.target)
            comp_bound |= t_names
            it = self.visit(gen.iter)
            gen.iter = ast.Call(func=ast.Name(id="_iter", ctx=ast.Load()), args=[it], keywords=[])
            gen.ifs = [self.visit(cond) for cond in gen.ifs]
        if kind == "list":
            node.elt = self.visit(node.elt)
        else:
            node.key = self.visit(node.key)
            node.value = self.visit(node.value)
        self.bound_stack.pop()
        return node

    def visit_Match(self, node: ast.Match):
        node.subject = self.visit(node.subject)
        outer_visible = self._visible_bound()
        case_end_bounds = []
        for case in node.cases:
            cb = set(outer_visible)
            case.pattern = self._visit_pattern(case.pattern, cb)
            self.bound_stack.append(cb)
            if case.guard is not None:
                g = self._guard_truth(case.guard)
                case.guard = ast.Call(
                    func=ast.Name(id="_eval_guard", ctx=ast.Load()),
                    args=[ast.Lambda(args=ast.arguments(
                        posonlyargs=[], args=[], vararg=None, kwonlyargs=[], kw_defaults=[], kwarg=None, defaults=[],
                    ), body=g)],
                    keywords=[],
                )
            case.body = [self.visit(s) for s in case.body]
            case_end_bounds.append(set(cb))
            self.bound_stack.pop()
        if case_end_bounds:
            common_bound = set(case_end_bounds[0])
            for cb in case_end_bounds[1:]:
                common_bound &= cb
            self.bound_stack[-1].update(common_bound)
        return node

    def _guard_truth(self, node: ast.AST) -> ast.AST:
        if isinstance(node, ast.BoolOp):
            vals = [self._guard_truth(v) for v in node.values]
            return ast.BoolOp(op=ast.And() if isinstance(node.op, ast.And) else ast.Or(), values=vals)
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
            return ast.UnaryOp(op=ast.Not(), operand=self._guard_truth(node.operand))
        return ast.Call(func=ast.Name(id="_g_truth", ctx=ast.Load()), args=[self._guard_value(node)], keywords=[])

    def _guard_value(self, node: ast.AST) -> ast.AST:
        if isinstance(node, ast.Constant):
            return self.visit_Constant(node)
        if isinstance(node, ast.Name):
            return self.visit_Name(node)
        if isinstance(node, ast.BoolOp):
            raise OracleShimError("BoolOp in value position of guard")
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
            operand = self._guard_truth(node.operand)
            return ast.Call(func=ast.Name(id="_g_bool_atom", ctx=ast.Load()), args=[operand], keywords=[])
        if isinstance(node, ast.UnaryOp):
            return ast.UnaryOp(op=node.op, operand=self._guard_value(node.operand))
        if isinstance(node, ast.BinOp):
            left = self._guard_value(node.left)
            right = self._guard_value(node.right)
            return ast.BinOp(left=left, op=node.op, right=right)
        if isinstance(node, ast.Compare):
            if len(node.ops) != 1:
                raise OracleShimError("comparison chain in guard")
            helper = GCALL.get(type(node.ops[0]))
            if helper is None:
                raise OracleShimError(f"unsupported guard comparison {type(node.ops[0]).__name__}")
            left = self._guard_value(node.left)
            right = self._guard_value(node.comparators[0])
            return ast.Call(func=ast.Name(id=helper, ctx=ast.Load()), args=[left, right], keywords=[])
        if isinstance(node, ast.Tuple):
            return ast.Tuple(elts=[self._guard_value(e) for e in node.elts], ctx=ast.Load())
        if isinstance(node, ast.List):
            return ast.List(elts=[self._guard_value(e) for e in node.elts], ctx=ast.Load())
        if isinstance(node, ast.Dict):
            return ast.Dict(
                keys=[self._guard_value(k) if k is not None else None for k in node.keys],
                values=[self._guard_value(v) for v in node.values],
            )
        raise OracleShimError(f"unsupported guard node {type(node).__name__}")


def run_cpython(source: str, function: str = "main") -> str:
    tree, _chars = parse_cell(source)
    tree = OracleTransformer().visit(tree)
    ast.fix_missing_locations(tree)
    code_obj = compile(tree, "<oracle>", "exec")
    ns = {
        "atoms": atoms,
        "_flocals": _flocals,
        "_iter": _iter,
        "_g_truth": _g_truth,
        "_g_lt": _g_lt,
        "_g_le": _g_le,
        "_g_gt": _g_gt,
        "_g_ge": _g_ge,
        "_g_eq": _g_eq,
        "_g_ne": _g_ne,
        "_g_bool_atom": _g_bool_atom,
        "_eval_guard": _eval_guard,
        "print": eel_print,
        "repr": eel_repr,
        "len": len,
        "range": eel_range,
        "zip": eel_zip,
        "enumerate": eel_enumerate,
        "map": eel_map,
        "filter": eel_filter,
        "reduce": eel_reduce,
        **_make_module_shims(),
    }
    exec(code_obj, ns)
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        ns[function]()
    return buf.getvalue()
