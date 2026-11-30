#!/usr/bin/env escript
%%! -noshell
%% A persistent eel REPL: it reads a list of abstract forms (as an Erlang term),
%% evaluates erl_eval:exprs with live bindings and answers `OK Value` / `ERR Reason`.
%% A `{'$pp', Form}` request returns `PP <base64>` — erl_pp of the form (to print the equivalent).
%% The runtime is the `eel_rt` module (see eel/runtime/eel_rt.erl): the same code the
%% module build uses. print output accumulates in the process dictionary and travels
%% as an `OUT <base64>` line.

main([RuntimeSource]) ->
    %% the runtime module travels as source: compile it and put it on the code path
    {ok, App} = application:ensure_all_started(compiler),
    _ = App,
    case compile:file(RuntimeSource, [return, {outdir, filename:dirname(RuntimeSource)}]) of
        {ok, eel_rt} -> ok;
        {ok, eel_rt, _} -> ok;
        Other -> io:format(standard_error, "cannot compile the runtime: ~p~n", [Other]), halt(3)
    end,
    true = code:add_patha(filename:dirname(RuntimeSource)),
    loop(erl_eval:new_bindings()).

loop(Bindings) ->
    case io:get_line("") of
        eof ->
            halt(0);
        Line ->
            case parse_term(string:trim(Line)) of
                {ok, {'$pp', Form}} ->
                    Source = unicode:characters_to_binary(erl_pp:expr(Form)),
                    io:put_chars("PP " ++ binary_to_list(base64:encode(Source)) ++ "\n"),
                    loop(Bindings);
                {ok, Forms} when is_list(Forms) ->
                    eval(Forms, Bindings);
                {ok, Other} ->
                    io:put_chars("ERR " ++ io_lib:format("~p", [{bad_request, Other}]) ++ "\n"),
                    loop(Bindings);
                {error, Reason} ->
                    io:put_chars("ERR " ++ io_lib:format("~p", [Reason]) ++ "\n"),
                    loop(Bindings)
            end
    end.

eval(Forms, Bindings) ->
    put(eel_out, []),
    try erl_eval:exprs(Forms, Bindings) of
        {value, Value, NewBindings} ->
            flush_out(),
            io:put_chars("OK " ++ io_lib:format("~p", [Value]) ++ "\n"),
            loop(NewBindings);
        Other ->
            flush_out(),
            io:put_chars("ERR " ++ io_lib:format("~p", [Other]) ++ "\n"),
            loop(Bindings)
    catch
        Class:Reason ->
            flush_out(),
            io:put_chars("ERR " ++ io_lib:format("~p", [{Class, Reason}]) ++ "\n"),
            loop(Bindings)
    end.

%% What a cell printed comes before the reply line, in its own frame (payload in base64).
flush_out() ->
    case get(eel_out) of
        undefined -> ok;
        [] -> ok;
        Out ->
            Text = unicode:characters_to_binary(lists:reverse(Out)),
            io:put_chars("OUT " ++ binary_to_list(base64:encode(Text)) ++ "\n")
    end,
    put(eel_out, []).

parse_term(Chars) ->
    case erl_scan:string(Chars) of
        {ok, Tokens, _} -> erl_parse:parse_term(Tokens);
        {error, E, _} -> {error, E}
    end.

