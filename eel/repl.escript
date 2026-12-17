#!/usr/bin/env escript
%%! +D -noshell
%% A persistent eel REPL: it reads a list of abstract forms (as an Erlang term),
%% compiles each cell into its own module in memory and answers `OK Value` / `ERR Reason`.
%% A `{'$pp', Form}` request returns `PP <base64>` — erl_pp of the form (to print the equivalent).
%% The runtime is the `eel_rt` module (see eel/runtime/eel_rt.erl): the same code the
%% module build uses.
%%
%% Every cell runs in its own process: an interrupt (`{'$interrupt'}`) kills the
%% cell's process and the bindings stay at the pre-cell state, so a blocked
%% `receive()` no longer dead-locks the session. The cell's print output travels as
%% an `OUT <base64>` line before its reply; an interrupted cell replies `INT`.
%%
%% The node starts with `+D` (see the `%%!` line) and a distributed name/cookie, which
%% the Python side sets through `ERL_FLAGS` (`-name … -setcookie …`): the `edb` debugger
%% (DAP over `erl_debugger`) can attach to the node and debug cells. Each cell compiles
%% to a module `eel_cell_<N>` with `debug_info`, `beam_debug_info`, `beam_debug_stack`
%% and `{source, Path}`, loaded with `code:load_binary` and run in its own process — so
%% breakpoints, stack frames and variables work line by line.
%%
%% Requests (Erlang terms, one per line):
%%   {cell, N, Path, Forms}.        → compile module `eel_cell_N` and run it. OK/ERR/INT.
%%   {compile_cell, N, Path, Forms}.→ compile and load module `eel_cell_N`, do not run.
%%                                    `OK eel_cell_N` / `ERR …` (for the debugger, which
%%                                    needs the module loaded before `setBreakpoints`).
%%   {run_cell, N}.                 → run the previously compiled module `eel_cell_N`.
%%   {'$drop', Names}.              → delete the given variable bindings (synchronization
%%                                    with the notebook document); `OK drop`.
%%   {'$pp', Form}.                 → PP <base64> (erl_pp of the form).
%%   '$interrupt'.                  → kill the running cell (INT).

main([RuntimeSource]) ->
    {ok, _App} = application:ensure_all_started(compiler),
    case compile:file(RuntimeSource, [return, {outdir, filename:dirname(RuntimeSource)}]) of
        {ok, eel_rt} -> ok;
        {ok, eel_rt, _} -> ok;
        Other -> io:format(standard_error, "cannot compile the runtime: ~p~n", [Other]), halt(3)
    end,
    true = code:add_patha(filename:dirname(RuntimeSource)),
    Session = self(),
    Reader = spawn(fun() -> reader(Session) end),
    session(Session, erl_eval:new_bindings(), Reader, none, #{}).

reader(Session) ->
    case io:get_line("") of
        eof -> Session ! {reader, eof};
        Line -> Session ! {reader, Line}, reader(Session)
    end.

session(Self, Bindings, Reader, Worker, CellModules) ->
    receive
        {reader, eof} ->
            halt(0);
        {reader, Line} when Worker =/= none ->
            case parse_term(string:trim(Line)) of
                {ok, '$interrupt'} ->
                    exit(Worker, kill),
                    io:put_chars("INT
"),
                    session(Self, Bindings, Reader, none, CellModules);
                _ ->
                    session(Self, Bindings, Reader, Worker, CellModules)
            end;
        {reader, Line} ->
            case parse_term(string:trim(Line)) of
                {ok, {'$pp', Form}} ->
                    Source = unicode:characters_to_binary(erl_pp:expr(Form)),
                    io:put_chars("PP " ++ binary_to_list(base64:encode(Source)) ++ "\n"),
                    session(Self, Bindings, Reader, none, CellModules);
                {ok, {'$drop', Names}} when is_list(Names) ->
                    NewBindings = lists:foldl(
                        fun(Name, Acc) -> erl_eval:del_binding(Name, Acc) end,
                        Bindings, Names),
                    io:put_chars("OK drop\n"),
                    session(Self, NewBindings, Reader, none, CellModules);
                {ok, '$interrupt'} ->
                    io:put_chars("INT no cell running\n"),
                    session(Self, Bindings, Reader, none, CellModules);
                {ok, {cell, CellNo, SourcePath, Forms}} when is_list(Forms), is_integer(CellNo) ->
                    Cell = spawn(fun() -> eval_cell(CellNo, SourcePath, Forms, Bindings, Self) end),
                    session(Self, Bindings, Reader, Cell, CellModules);
                {ok, {compile_cell, CellNo, SourcePath, Forms}} when is_list(Forms), is_integer(CellNo) ->
                    case compile_cell(CellNo, SourcePath, Forms) of
                        {ok, Mod, Args} ->
                            io:put_chars("OK " ++ atom_to_list(Mod) ++ "\n"),
                            session(Self, Bindings, Reader, none, CellModules#{CellNo => {Mod, Args}});
                        {error, Reason} ->
                            io:put_chars("ERR " ++ io_lib:format("~p", [Reason]) ++ "\n"),
                            session(Self, Bindings, Reader, none, CellModules)
                    end;
                {ok, {run_cell, CellNo}} when is_integer(CellNo) ->
                    case maps:find(CellNo, CellModules) of
                        {ok, {Mod, Args}} ->
                            Cell = spawn(fun() -> run_loaded(Mod, Args, Bindings, Self) end),
                            session(Self, Bindings, Reader, Cell, CellModules);
                        error ->
                            io:put_chars("ERR " ++ io_lib:format("~p", [{no_such_cell, CellNo}]) ++ "\n"),
                            session(Self, Bindings, Reader, none, CellModules)
                    end;
                {ok, Other} ->
                    io:put_chars("ERR " ++ io_lib:format("~p", [{bad_request, Other}]) ++ "\n"),
                    session(Self, Bindings, Reader, none, CellModules);
                {error, Reason} ->
                    io:put_chars("ERR " ++ io_lib:format("~p", [Reason]) ++ "\n"),
                    session(Self, Bindings, Reader, none, CellModules)
            end;
        {done, _CellPid, {ok, Value, NewBindings}, Out} ->
            flush_out(Out),
            %% The value is base64 of the pretty-printed term: ~p may contain line
            %% breaks (maps, long lists), and the reply protocol is one line per reply.
            Text = unicode:characters_to_binary(io_lib:format("~p", [Value])),
            io:put_chars("OKV " ++ binary_to_list(base64:encode(Text)) ++ "\n"),
            session(Self, NewBindings, Reader, none, CellModules);
        {done, _CellPid, {error, Other}, Out} ->
            flush_out(Out),
            io:put_chars("ERR " ++ io_lib:format("~p", [Other]) ++ "\n"),
            session(Self, Bindings, Reader, none, CellModules);
        {done, _CellPid, {crash, Class, Reason}, Out} ->
            flush_out(Out),
            io:put_chars("ERR " ++ io_lib:format("~p", [{Class, Reason}]) ++ "\n"),
            session(Self, Bindings, Reader, none, CellModules)
    end.

%% One cell: compile it into a module and run it (the non-debug path).
eval_cell(CellNo, SourcePath, Forms, Bindings, Session) ->
    case compile_cell(CellNo, SourcePath, Forms) of
        {ok, Mod, Args} ->
            run_loaded(Mod, Args, Bindings, Session);
        {error, Reason} ->
            Session ! {done, self(), {error, Reason}, undefined}
    end.

%% The cell is `{call, L, {fun, L, {clauses, [Clause]}}, Args}`: the anonymous function
%% the session compiled. The clause becomes the module's `run/Arity`; the arguments are
%% evaluated against the current bindings and passed to it.
compile_cell(CellNo, SourcePath, Forms) ->
    try
        [{call, _L, {'fun', _FL, {clauses, [Clause]}}, Args}] = Forms,
        {clause, CL, Params, _Guard, _Body} = Clause,
        Mod = list_to_atom("eel_cell_" ++ integer_to_list(CellNo)),
        Arity = length(Params),
        ModuleForms = [
            {attribute, 1, module, Mod},
            {attribute, 1, compile, [no_auto_import, nowarn_ignored, nowarn_unused_vars,
                                     nowarn_unused_function, nowarn_nomatch, inline]},
            {attribute, 1, export, [{run, Arity}]},
            {function, CL, run, Arity, [Clause]}
        ],
        Options = [return, debug_info, beam_debug_info, beam_debug_stack, {source, SourcePath}],
        case compile:forms(ModuleForms, Options) of
            {ok, Mod, Binary} ->
                {module, Mod} = code:load_binary(Mod, SourcePath, Binary),
                {ok, Mod, Args};
            {ok, Mod, Binary, _Warnings} ->
                {module, Mod} = code:load_binary(Mod, SourcePath, Binary),
                {ok, Mod, Args};
            {error, Errors, _Warnings} ->
                {error, {cell_compile, Errors}}
        end
    catch
        Class:Reason -> {error, {Class, Reason}}
    end.

%% Run an already-loaded cell module in this process (the cell's own process).
run_loaded(Mod, Args, Bindings, Session) ->
    put(eel_out, []),
    Result =
        try
            ArgValues = [arg_value(Arg, Bindings) || Arg <- Args],
            case apply(Mod, run, ArgValues) of
                {eel_cell, Value, Pairs} when is_list(Pairs) ->
                    NewBindings = lists:foldl(fun({N, V}, Acc) -> erl_eval:add_binding(N, V, Acc) end,
                                              Bindings, Pairs),
                    {ok, Value, NewBindings};
                Value ->
                    {ok, Value, Bindings}
            end
        catch
            Class:Reason -> {crash, Class, Reason}
        end,
    Session ! {done, self(), Result, get(eel_out)}.

arg_value(Arg, Bindings) ->
    {value, Value, _} = erl_eval:expr(Arg, Bindings),
    Value.

%% What a cell printed comes before the reply line, in its own frame (payload in base64).
flush_out(Out) ->
    case Out of
        undefined -> ok;
        [] -> ok;
        _ ->
            Text = unicode:characters_to_binary(lists:reverse(Out)),
            io:put_chars("OUT " ++ binary_to_list(base64:encode(Text)) ++ "\n")
    end.

parse_term(Chars) ->
    case erl_scan:string(Chars) of
        {ok, Tokens, _} -> erl_parse:parse_term(Tokens);
        {error, E, _} -> {error, E}
    end.
