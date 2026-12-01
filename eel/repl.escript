#!/usr/bin/env escript
%%! -noshell
%% A persistent eel REPL: it reads a list of abstract forms (as an Erlang term),
%% evaluates erl_eval:exprs with live bindings and answers `OK Value` / `ERR Reason`.
%% A `{'$pp', Form}` request returns `PP <base64>` — erl_pp of the form (to print the equivalent).
%% The runtime is the `eel_rt` module (see eel/runtime/eel_rt.erl): the same code the
%% module build uses.
%%
%% Every cell evaluates in its own process: an interrupt (`{'$interrupt'}`) kills the
%% cell's process and the bindings stay at the pre-cell state, so a blocked
%% `receive()` no longer dead-locks the session. The cell's print output travels as
%% an `OUT <base64>` line before its reply; an interrupted cell replies `INT`.

main([RuntimeSource]) ->
    %% the runtime module travels as source: compile it and put it on the code path
    {ok, _App} = application:ensure_all_started(compiler),
    case compile:file(RuntimeSource, [return, {outdir, filename:dirname(RuntimeSource)}]) of
        {ok, eel_rt} -> ok;
        {ok, eel_rt, _} -> ok;
        Other -> io:format(standard_error, "cannot compile the runtime: ~p~n", [Other]), halt(3)
    end,
    true = code:add_patha(filename:dirname(RuntimeSource)),
    Session = self(),
    Reader = spawn(fun() -> reader(Session) end),
    session(Session, erl_eval:new_bindings(), Reader, none).

%% The reader keeps stdin out of the session loop: the session stays free to react
%% to an interrupt while a cell runs.
reader(Session) ->
    case io:get_line("") of
        eof -> Session ! {reader, eof};
        Line -> Session ! {reader, Line}, reader(Session)
    end.

session(Self, Bindings, Reader, Worker) ->
    receive
        {reader, eof} ->
            halt(0);
        {reader, Line} when Worker =/= none ->
            %% a cell is running: only an interrupt is acted upon, the rest waits
            case parse_term(string:trim(Line)) of
                {ok, '$interrupt'} ->
                    exit(Worker, kill),
                    io:put_chars("INT
"),
                    session(Self, Bindings, Reader, none);
                _ ->
                    session(Self, Bindings, Reader, Worker)
            end;
        {reader, Line} ->
            case parse_term(string:trim(Line)) of
                {ok, {'$pp', Form}} ->
                    Source = unicode:characters_to_binary(erl_pp:expr(Form)),
                    io:put_chars("PP " ++ binary_to_list(base64:encode(Source)) ++ "\n"),
                    session(Self, Bindings, Reader, none);
                {ok, '$interrupt'} ->
                    io:put_chars("INT no cell running\n"),
                    session(Self, Bindings, Reader, none);
                {ok, Forms} when is_list(Forms) ->
                    Cell = spawn(fun() -> eval_cell(Forms, Bindings, Self) end),
                    session(Self, Bindings, Reader, Cell);
                {ok, Other} ->
                    io:put_chars("ERR " ++ io_lib:format("~p", [{bad_request, Other}]) ++ "\n"),
                    session(Self, Bindings, Reader, none);
                {error, Reason} ->
                    io:put_chars("ERR " ++ io_lib:format("~p", [Reason]) ++ "\n"),
                    session(Self, Bindings, Reader, none)
            end;
        {done, _CellPid, {ok, Value, NewBindings}, Out} ->
            flush_out(Out),
            io:put_chars("OK " ++ io_lib:format("~p", [Value]) ++ "\n"),
            session(Self, NewBindings, Reader, none);
        {done, _CellPid, {error, Other}, Out} ->
            flush_out(Out),
            io:put_chars("ERR " ++ io_lib:format("~p", [Other]) ++ "\n"),
            session(Self, Bindings, Reader, none);
        {done, _CellPid, {crash, Class, Reason}, Out} ->
            flush_out(Out),
            io:put_chars("ERR " ++ io_lib:format("~p", [{Class, Reason}]) ++ "\n"),
            session(Self, Bindings, Reader, none)
    end.

%% One cell in its own process: bindings come in, the result and the new bindings go
%% back. print output accumulates in this process's dictionary (eel_rt:print reads it).
%% A cell compiled by eel.session is a fun applied to the visible names; its value
%% {eel_cell, Value, Pairs} carries every name the cell leaves to the next cells.
eval_cell(Forms, Bindings, Session) ->
    put(eel_out, []),
    Result =
        try erl_eval:exprs(Forms, Bindings) of
            {value, {eel_cell, Value, Pairs}, Bs} when is_list(Pairs) ->
                NewBindings = lists:foldl(fun({N, V}, Acc) -> erl_eval:add_binding(N, V, Acc) end,
                                          Bs, Pairs),
                {ok, Value, NewBindings};
            {value, Value, NewBindings} -> {ok, Value, NewBindings};
            Other -> {error, Other}
        catch
            Class:Reason -> {crash, Class, Reason}
        end,
    Session ! {done, self(), Result, get(eel_out)}.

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
