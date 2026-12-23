"""Deterministic grammar fuzzer for the eel/CPython oracle subset (spec.md §9.2).

Input: a random.Random instance (seeded by caller). Every generated program is a
valid eel module with optional top-level `from Lists import map [as alias]` and
`def main():` that never fails at runtime on either BEAM or CPython oracle.
"""
from __future__ import annotations

import random

STR_POOL = ["", "a", "b", "ab", "ba", "xy", "ok"]
ATOM_POOL = ["Ok", "MyError", "True", "False", "None"]
DICT_KEYS = ["k1", "k2", "k3"]


class ProgramGen:
    def __init__(self, rng: random.Random):
        self.rng = rng
        self.counter = 0
        self.used: set[str] = set()

    def fresh(self, prefix: str = "v") -> str:
        while True:
            self.counter += 1
            name = f"{prefix}{self.counter}"
            if name not in self.used and name not in ("range", "zip", "map", "print", "repr", "len", "list", "int"):
                self.used.add(name)
                return name

    # ---- basic typed expressions (never raise at runtime) ----

    def int_expr(self, env: dict[str, str], depth: int = 2) -> str:
        ints = [k for k, t in env.items() if t == "int"]
        r = self.rng
        choices = ["lit", "lit"] + (["var"] * 2 if ints else [])
        if depth > 0:
            choices += ["binop", "len", "tern"]
        c = r.choice(choices)
        if c == "lit":
            return str(r.choice([0, 1, 2, 3, 4, 5, 7, 10, -2, -5]))
        if c == "var":
            return r.choice(ints)
        if c == "binop":
            op = r.choice(["+", "-", "*"])
            return f"({self.int_expr(env, depth - 1)} {op} {self.int_expr(env, depth - 1)})"
        if c == "len":
            return f"len({self.len_target(env)})"
        # tern
        cnd = self.cond_expr(env, 1)
        a = self.int_expr(env, depth - 1)
        b = self.int_expr(env, depth - 1)
        return f"({a} if {cnd} else {b})"

    def len_target(self, env: dict[str, str]) -> str:
        pools = [k for k, t in env.items() if t in ("list_int", "list_str", "tuple_ii", "map_ki")]
        r = self.rng
        opts = ['"abc"', '"a"', "[1, 2, 3]", "(1, 2)"]
        if pools:
            opts += [r.choice(pools) for _ in range(3)]
        return r.choice(opts)

    def str_expr(self, env: dict[str, str], depth: int = 1) -> str:
        strs = [k for k, t in env.items() if t == "str"]
        r = self.rng
        choices = ["lit", "lit"] + (["var"] * 2 if strs else [])
        if depth > 0:
            choices += ["concat", "tern"]
        c = r.choice(choices)
        if c == "lit":
            return repr(r.choice(STR_POOL))
        if c == "var":
            return r.choice(strs)
        if c == "concat":
            return f"({self.str_expr(env, depth - 1)} + {self.str_expr(env, depth - 1)})"
        cnd = self.cond_expr(env, 1)
        a = self.str_expr(env, depth - 1)
        b = self.str_expr(env, depth - 1)
        return f"({a} if {cnd} else {b})"

    def atom_expr(self, env: dict[str, str]) -> str:
        atoms = [k for k, t in env.items() if t == "atom"]
        r = self.rng
        if atoms and r.random() < 0.5:
            return r.choice(atoms)
        return r.choice(ATOM_POOL)

    def cond_expr(self, env: dict[str, str], depth: int = 1) -> str:
        r = self.rng
        choices = ["eq_int", "cmp_int", "eq_str", "in_list_int", "in_str", "in_dict", "bool_lit"]
        if depth > 0:
            choices += ["not", "and", "or", "eq_atom"]
        c = r.choice(choices)
        if c == "eq_int":
            op = r.choice(["==", "!="])
            return f"({self.int_expr(env, 1)} {op} {self.int_expr(env, 1)})"
        if c == "cmp_int":
            op = r.choice(["<", "<=", ">", ">="])
            return f"({self.int_expr(env, 1)} {op} {self.int_expr(env, 1)})"
        if c == "eq_str":
            op = r.choice(["==", "!="])
            return f"({self.str_expr(env, 1)} {op} {self.str_expr(env, 1)})"
        if c == "eq_atom":
            op = r.choice(["==", "!="])
            return f"({self.atom_expr(env)} {op} {self.atom_expr(env)})"
        if c == "in_list_int":
            op = r.choice(["in", "not in"])
            xs = [k for k, t in env.items() if t == "list_int"]
            target = r.choice(xs) if xs and r.random() < 0.5 else "[" + ", ".join(str(r.choice([0, 1, 2, 3])) for _ in range(r.randint(0, 3))) + "]"
            return f"({self.int_expr(env, 0)} {op} {target})"
        if c == "in_str":
            op = r.choice(["in", "not in"])
            return f"({repr(r.choice(['a', 'b', 'x', 'ab', '']))} {op} {self.str_expr(env, 1)})"
        if c == "in_dict":
            maps = [k for k, t in env.items() if t == "map_ki"]
            op = r.choice(["in", "not in"])
            if maps:
                m = r.choice(maps)
                key = repr(r.choice(DICT_KEYS))
                return f"({key} {op} {m})"
            return f"({repr(r.choice(DICT_KEYS))} {op} {{'k1': 1}})"
        if c == "bool_lit":
            return r.choice(["True", "False"])
        if c == "not":
            return f"(not {self.cond_expr(env, depth - 1)})"
        op = "and" if c == "and" else "or"
        return f"({self.cond_expr(env, depth - 1)} {op} {self.cond_expr(env, depth - 1)})"

    def printable_expr(self, env: dict[str, str], depth: int = 1) -> tuple[str, str]:
        """Return (source, tag) of a value safe to pass to print() with identical repr."""
        r = self.rng
        opts = ["int", "str", "atom", "list_i", "tuple2"]
        if depth > 0:
            opts.append("tern")
        c = r.choice(opts)
        if c == "int":
            return self.int_expr(env, 2), "int"
        if c == "str":
            return self.str_expr(env, 2), "str"
        if c == "atom":
            return self.atom_expr(env), "atom"
        if c == "list_i":
            n = r.randint(0, 3)
            if n == 0:
                return "[]", "list_int"
            return "[" + ", ".join(self.int_expr(env, 0) for _ in range(n)) + "]", "list_int"
        if c == "tuple2":
            return f"({self.int_expr(env, 0)}, {self.str_expr(env, 1)})", "tuple_si"
        tag = r.choice(["int", "str", "atom"])
        if tag == "int":
            a, b = self.int_expr(env, 1), self.int_expr(env, 1)
        elif tag == "str":
            a, b = self.str_expr(env, 1), self.str_expr(env, 1)
        else:
            a, b = self.atom_expr(env), self.atom_expr(env)
        cnd = self.cond_expr(env, 1)
        return f"({a} if {cnd} else {b})", tag

    # ---- guards (value_pos respected) ----

    def guard_value(self, env: dict[str, str], depth: int = 1) -> tuple[str, str]:
        r = self.rng
        tag = r.choice(["int", "int", "str", "atom"])
        if tag == "int":
            cands = [k for k, t in env.items() if t == "int"]
            if depth > 0 and r.random() < 0.5:
                a = self.guard_value_int(env, depth - 1)
                b = self.guard_value_int(env, depth - 1)
                op = r.choice(["+", "-", "*"])
                return f"({a} {op} {b})", "int"
            if cands and r.random() < 0.5:
                return r.choice(cands), "int"
            return str(r.choice([0, 1, 2, 3, 5])), "int"
        if tag == "str":
            return self.str_expr(env, 0), "str"
        return self.atom_expr(env), "atom"

    def guard_value_int(self, env: dict[str, str], depth: int) -> str:
        cands = [k for k, t in env.items() if t == "int"]
        if cands and self.rng.random() < 0.4:
            return self.rng.choice(cands)
        return str(self.rng.choice([0, 1, 2, 3]))

    def guard_truth(self, env: dict[str, str], depth: int = 1) -> str:
        r = self.rng
        opts = ["cmp", "cmp", "var_truth"]
        if depth > 0:
            opts += ["and", "or", "not"]
        c = r.choice(opts)
        if c == "cmp":
            kind = r.choice(["int", "str", "atom"])
            op = r.choice(["==", "!="]) if kind == "atom" else r.choice(["==", "!=", "<", "<="])
            a, _ = self._guard_typed_value(env, kind, 1)
            b, _ = self._guard_typed_value(env, kind, 1)
            return f"({a} {op} {b})"
        if c == "var_truth":
            v, _ = self.guard_value(env, 0)
            return v if v.isidentifier() and not v[0].isupper() else f"({v} == {v})"
        if c == "not":
            return f"(not {self.guard_truth(env, depth - 1)})"
        op = "and" if c == "and" else "or"
        return f"({self.guard_truth(env, depth - 1)} {op} {self.guard_truth(env, depth - 1)})"

    def _guard_typed_value(self, env, kind: str, depth: int) -> tuple[str, str]:
        if kind == "int":
            cands = [k for k, t in env.items() if t == "int"]
            if cands and self.rng.random() < 0.5:
                return self.rng.choice(cands), "int"
            return str(self.rng.choice([0, 1, 2, 3])), "int"
        if kind == "str":
            return self.str_expr(env, 0), "str"
        return self.atom_expr(env), "atom"

    # ---- top-level program ----

    def gen_program(self) -> str:
        r = self.rng
        header_lines = []
        mode = r.choice(["none", "Lists_direct", "from_map", "from_map_as"])
        map_local = None
        if mode == "Lists_direct":
            pass  # Lists.map(...) called directly
        elif mode == "from_map":
            header_lines.append("from Lists import map")
            map_local = "map"
        elif mode == "from_map_as":
            alias = self.fresh("mp")
            header_lines.append(f"from Lists import map as {alias}")
            map_local = alias

        env: dict[str, str] = {}
        map_keys: dict[str, set[str]] = {}
        lambdas: dict[str, int] = {}  # name -> increment K in (lambda p: p + K)
        body: list[str] = []

        # Seed initial bindings so expressions have variables right away
        seed_v = self.fresh()
        body.append(f"{seed_v} = {r.randint(0, 5)}")
        env[seed_v] = "int"
        seed_s = self.fresh()
        body.append(f"{seed_s} = {repr(r.choice(STR_POOL))}")
        env[seed_s] = "str"

        n_stmts = r.randint(8, 18)
        for _ in range(n_stmts):
            stmt_kind = r.choice([
                "bind_int", "bind_str", "bind_atom", "bind_list", "bind_tuple", "bind_map",
                "print", "print", "if_block", "match_block", "comp_list", "comp_dict",
                "lambda_def", "map_builtin", "lists_map", "zip_enumerate",
            ])
            self._emit_stmt(stmt_kind, env, map_keys, lambdas, body, map_local, mode)

        if len(header_lines) > 0:
            src = "\n".join(header_lines) + "\n\n\ndef main():\n" + "\n".join("    " + ln for ln in body) + "\n"
        else:
            src = "def main():\n" + "\n".join("    " + ln for ln in body) + "\n"
        # Sanity: must be parseable by Python ast
        import ast
        ast.parse(src)
        return src

    def _int_value_for(self, env, map_keys, tag: str) -> str:
        if tag == "int":
            return self.int_expr(env, 1)
        raise AssertionError(tag)

    def _emit_stmt(self, kind, env, map_keys, lambdas, body, map_local, mode) -> None:
        r = self.rng

        if kind == "bind_int":
            name = self.fresh()
            # sometimes use a lambda result
            lam_names = list(lambdas.keys())
            if lam_names and r.random() < 0.4:
                ln = r.choice(lam_names)
                body.append(f"{name} = {ln}({r.randint(0, 9)})")
            else:
                body.append(f"{name} = {self.int_expr(env, 2)}")
            env[name] = "int"
            return

        if kind == "bind_str":
            name = self.fresh()
            body.append(f"{name} = {self.str_expr(env, 2)}")
            env[name] = "str"
            return

        if kind == "bind_atom":
            name = self.fresh()
            body.append(f"{name} = {self.atom_expr(env)}")
            env[name] = "atom"
            return

        if kind == "bind_list":
            name = self.fresh()
            tag = r.choice(["list_int", "list_str"])
            if tag == "list_int":
                vals = [self.int_expr(env, 0) for _ in range(r.randint(1, 3))]
            else:
                vals = [self.str_expr(env, 0) for _ in range(r.randint(1, 3))]
            body.append(f"{name} = [{', '.join(vals)}]")
            env[name] = tag
            return

        if kind == "bind_tuple":
            name = self.fresh()
            body.append(f"{name} = ({self.int_expr(env, 0)}, {self.int_expr(env, 1)})")
            env[name] = "tuple_ii"
            return

        if kind == "bind_map":
            name = self.fresh()
            nkeys = r.randint(1, 3)
            keys = r.sample(DICT_KEYS, nkeys)
            pairs = [f"{repr(k)}: {self.int_expr(env, 0)}" for k in keys]
            body.append(f"{name} = {{{', '.join(pairs)}}}")
            env[name] = "map_ki"
            map_keys[name] = set(keys)
            # immediately read via safe key access too
            if r.random() < 0.5:
                k = r.choice(keys)
                body.append(f"print({name}[{repr(k)}])")
            return

        if kind == "print":
            # avoid printing bare list/map variables whose element tags are unknown for print;
            # printable_expr returns controlled values
            code_s, _tag = self.printable_expr(env, 1)
            body.append(f"print({code_s})")
            # occasionally print a map var length / membership / existing key
            maps = [k for k, t in env.items() if t == "map_ki"]
            if maps and r.random() < 0.35:
                m = r.choice(maps)
                c = r.choice(["len", "in", "key"])
                if c == "len":
                    body.append(f"print(len({m}))")
                elif c == "in":
                    body.append(f"print({repr(r.choice(DICT_KEYS))} in {m})")
                else:
                    k = r.choice(sorted(map_keys[m]))
                    body.append(f"print({m}[{repr(k)}])")
            return

        if kind == "if_block":
            cnd = self.cond_expr(env, 2)
            jname = self.fresh("j")
            jtag = r.choice(["int", "str"])
            env_t = dict(env)
            env_e = dict(env)
            b1: list[str] = []
            b2: list[str] = []
            # assign same fresh name jname with same tag in both branches
            if jtag == "int":
                b1.append(f"{jname} = {self.int_expr(env_t, 1)}")
                b2.append(f"{jname} = {self.int_expr(env_e, 1)}")
            else:
                b1.append(f"{jname} = {self.str_expr(env_t, 1)}")
                b2.append(f"{jname} = {self.str_expr(env_e, 1)}")
            # extra local branch bindings not read after merge (use fresh unique names)
            for _ in range(r.randint(0, 1)):
                extra = self.fresh("b")
                b1.append(f"{extra} = {self.int_expr(env_t, 0)}")
                env_t[extra] = "int"
                b1.append(f"print({extra})")
            for _ in range(r.randint(0, 1)):
                extra = self.fresh("b")
                b2.append(f"{extra} = {self.int_expr(env_e, 0)}")
                env_e[extra] = "int"
                b2.append(f"print({extra})")
            body.append(f"if {cnd}:")
            body.extend("    " + ln for ln in b1)
            if r.random() < 0.8:
                body.append("else:")
                body.extend("    " + ln for ln in b2)
                env[jname] = jtag
            else:
                # no else: jname only assigned in one branch -> do NOT read after merge
                pass
            return

        if kind == "match_block":
            self._emit_match(env, body)
            return

        if kind == "comp_list":
            self._emit_comp_list(env, body)
            return

        if kind == "comp_dict":
            t = self.fresh("c")
            it_env = dict(env)
            it = self._iter_source(it_env, r.choice(["list_int", "any_int_list"]))
            body_key_cond = f"({t} < 2)"
            dname = self.fresh("d")
            body.append(f"{dname} = {{('k1' if {body_key_cond} else 'k2'): ({t} + 1) for {t} in {it}}}")
            body.append(f"print(len({dname}))")
            return

        if kind == "lambda_def":
            fname = self.fresh("f")
            p = self.fresh("p")
            k = r.randint(1, 4)
            lambdas[fname] = k
            body.append(f"{fname} = lambda {p}: {p} + {k}")
            body.append(f"print({fname}({r.randint(0, 10)}))")
            return

        if kind == "map_builtin":
            p = self.fresh("p")
            xs = self._int_list_source(env)
            body.append(f"print(map(lambda {p}: {p} * 2, {xs}))")
            return

        if kind == "lists_map":
            p = self.fresh("p")
            xs = self._int_list_source(env)  # must be an actual list for lists:map
            if mode == "Lists_direct" or (mode == "none" and r.random() < 0.5):
                fn_call = "Lists.map"
            else:
                fn_call = map_local if map_local is not None else "map"
                if fn_call == "map":
                    # builtin map shadows import? avoid ambiguity: call Lists.map
                    fn_call = "Lists.map"
            body.append(f"print({fn_call}(lambda {p}: {p} + 3, {xs}))")
            return

        if kind == "zip_enumerate":
            xs = self._int_list_source(env)
            choice = r.choice(["zip2", "zip0", "zip1", "enum1", "enum2"])
            if choice == "zip2":
                ys = self._int_list_source(env)
                body.append(f"print(zip({xs}, {ys}))")
            elif choice == "zip0":
                body.append("print(zip())")
            elif choice == "zip1":
                body.append(f"print(zip({xs}))")
            elif choice == "enum1":
                body.append(f"print(enumerate({xs}))")
            else:
                body.append(f"print(enumerate({xs}, {r.randint(0, 5)}))")
            return

        raise AssertionError(kind)

    def _int_list_source(self, env: dict[str, str]) -> str:
        r = self.rng
        lists_i = [k for k, t in env.items() if t == "list_int"]
        opts = ["[1, 2, 3]", "[0, 4]", "[5]", "[]"]
        if lists_i:
            opts += [r.choice(lists_i)] * 3
        return r.choice(opts)

    def _iter_source(self, env: dict[str, str], hint: str) -> str:
        r = self.rng
        opts = ["[0, 1, 2]", "[1, 3, 4, 5]"]
        lists_i = [k for k, t in env.items() if t == "list_int"]
        opts += lists_i
        opts.append(f"range(0, {r.randint(2, 6)}, {r.choice([1, 2])})")
        return r.choice(opts)

    def _emit_comp_list(self, env, body) -> None:
        r = self.rng
        t1 = self.fresh("c")
        t1_tag = r.choice(["int", "int", "str"])
        if t1_tag == "int":
            it1 = self._iter_source(env, "int")
        else:
            list_strs = [k for k, t in env.items() if t == "list_str"]
            it1 = r.choice(list_strs) if list_strs else "['a', 'b', 'c']"
        inner_env = dict(env)
        inner_env[t1] = "int" if t1_tag == "int" else "str"

        gens = [(t1, it1, t1_tag)]
        use_two = r.random() < 0.3
        t2 = None
        if use_two:
            t2 = self.fresh("c")
            it2 = self._iter_source(env, "int")
            gens.append((t2, it2, "int"))
            inner_env[t2] = "int"

        env1 = dict(env)
        env1[t1] = "int" if t1_tag == "int" else "str"
        filters1 = []
        if r.random() < 0.6:
            filters1.append(self.cond_expr(env1, 1))

        if use_two and t2 is not None:
            inner_env2 = dict(inner_env)
            filters2 = []
            if r.random() < 0.5:
                filters2.append(self.cond_expr(inner_env2, 1))
            elt = self.int_expr(inner_env2, 0)
            comp_src = "[" + elt + " for " + t1 + " in " + it1
            comp_src += "".join(f" if {f}" for f in filters1)
            comp_src += f" for {t2} in {it2}" + "".join(f" if {f}" for f in filters2)
            comp_src += "]"
        else:
            inner_env1 = dict(env1)
            elt = self.int_expr(inner_env1, 0) if t1_tag == "int" else self.str_expr(inner_env1, 0)
            comp_src = "[" + elt + " for " + t1 + " in " + it1 + "".join(f" if {f}" for f in filters1) + "]"

        vname = self.fresh()
        body.append(f"{vname} = {comp_src}")
        body.append(f"print({vname})")

    def _emit_match(self, env, body) -> None:
        r = self.rng
        single = r.random() < 0.3
        m_kind = r.choice(["int", "str", "atom", "tuple_ii"])

        if single:
            # Guaranteed to match on its single clause -> safe without fallback.
            subj_var = None
            if m_kind == "tuple_ii":
                subj = self.int_pair_source(env)
                y1 = self.fresh("y")
                y2 = self.fresh("y")
                body.append(f"match {subj}:")
                body.append(f"    case ({y1}, {y2}):")
                body.append(f"        print({y1})")
                body.append(f"        print({y2})")
                return
            if m_kind == "int":
                subj_val = r.choice([0, 1, 2, 3])
                subj = str(subj_val)
                inner_env = dict(env)
                if r.random() < 0.5:
                    cap = self.fresh("y")
                    body.append(f"match {subj}:")
                    guard = ""
                    if r.random() < 0.4:
                        guard = " if True"
                    body.append(f"    case {cap}{guard}:")
                    body.append(f"        print({cap})")
                    env[cap] = "int"
                    body.append(f"print({cap} + 1)")
                else:
                    body.append(f"match {subj}:")
                    body.append(f"    case {subj}:")
                    body.append(f"        print({subj_val + 1})")
                return
            if m_kind == "str":
                lit = repr(r.choice(["a", "b", "ab"]))
                cap = self.fresh("y")
                body.append(f"match {lit}:")
                body.append(f"    case {cap}:")
                body.append(f"        print({cap})")
                env[cap] = "str"
                return
            # atom single clause
            atom = r.choice(["Ok", "MyError", "True"])
            cap = self.fresh("y")
            body.append(f"match {atom}:")
            body.append(f"    case {cap}:")
            body.append(f"        print({cap})")
            env[cap] = "atom"
            return

        # multi-branch match with catch-all last arm -> never case_clause
        join_name = self.fresh("m")
        if m_kind == "int":
            subj = self.int_expr(env, 1)
            pats = [
                ("0", {}, "int"),
                ("1 | 2", {}, "int"),
                (None, "capture_guard_int", "int"),
            ]
            chosen = [p for p in pats if r.random() < 0.7]
            if not chosen:
                chosen = [pats[0]]
            # avoid leading bare capture with guard? guard capture has guard so may fall through
            body.append(f"match {subj}:")
            for pat_src, cap_kind, ptag in chosen:
                cb_env = dict(env)
                if cap_kind == "capture_guard_int":
                    cap = self.fresh("x")
                    cb_env[cap] = "int"
                    g = self.guard_truth(cb_env, 1)
                    body.append(f"    case {cap} if {g}:")
                else:
                    body.append(f"    case {pat_src}:")
                    cap = None
                mval = self.int_expr(cb_env, 1)
                body.append(f"        {join_name} = {mval}")
                body.append(f"        print({join_name})")
            body.append("    case _:")
            body.append(f"        {join_name} = {self.int_expr(env, 1)}")
            body.append(f"        print({join_name})")
            env[join_name] = "int"
            return

        if m_kind == "str":
            subj = self.str_expr(env, 1)
            lits = r.sample(["'a'", "'b'", "'ab'", "'ok'"], r.randint(2, 3))
            body.append(f"match {subj}:")
            for lit in lits:
                body.append(f"    case {lit}:")
                body.append(f"        {join_name} = {self.int_expr(env, 0)}")
                body.append(f"        print({join_name})")
            body.append("    case _:")
            body.append(f"        {join_name} = {self.int_expr(env, 0)}")
            body.append(f"        print({join_name})")
            env[join_name] = "int"
            return

        if m_kind == "atom":
            atom_lits = r.sample(["Ok", "MyError", "True", "False", "None"], r.randint(2, 3))
            body.append(f"match {self.atom_expr(env)}:")
            for alit in atom_lits:
                body.append(f"    case {alit}:")
                body.append(f"        {join_name} = {self.int_expr(env, 0)}")
            body.append("    case _:")
            body.append(f"        {join_name} = {self.int_expr(env, 0)}")
            body.append(f"        print({join_name})")
            env[join_name] = "int"
            return

        # tuple_ii subject (pattern capture names must be globally fresh per program)
        subj = self.int_pair_source(env)
        body.append(f"match {subj}:")
        if r.random() < 0.5:
            cap_b = self.fresh("t")
            body.append(f"    case (1, {cap_b}):")
            body.append(f"        {join_name} = {cap_b}")
            body.append(f"        print({join_name})")
        else:
            cap_a = self.fresh("t")
            body.append(f"    case ({cap_a}, 0):")
            body.append(f"        {join_name} = {cap_a}")
            body.append(f"        print({join_name})")
        body.append("    case _:")
        body.append(f"        {join_name} = {self.int_expr(env, 0)}")
        body.append(f"        print({join_name})")
        env[join_name] = "int"

    def int_pair_source(self, env: dict[str, str]) -> str:
        tvars = [k for k, t in env.items() if t == "tuple_ii"]
        if tvars and self.rng.random() < 0.5:
            return self.rng.choice(tvars)
        return f"({self.int_expr(env, 0)}, {self.int_expr(env, 0)})"


def gen_program(rng: random.Random, index: int = 0) -> str:
    """Generate one self-contained eel module source string (seeded via `rng`)."""
    return ProgramGen(rng).gen_program()
