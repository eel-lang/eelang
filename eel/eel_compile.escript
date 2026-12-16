#!/usr/bin/env escript
%%! -noshell
%% Compiling eel Erlang abstract forms (the new era compiler).
%%
%% stdin loop: one request per line, one reply per line (an escript inside a Python
%% process):
%%   {compile, EtfPath, ErlFlag}.  → OK | ERR <base64 of the text>
%%   {runtime, SrcPath, EbinDir}.  → OK | ERR <base64 of the text>  (eel_rt.erl → eel_rt.beam)
%%   {pp, EtfPath}.                → OK <base64 of the erl_pp text>
%%   {ping}.                       → OK <base64 "version=… compiled=…">
%%   {stop}.                       → OK, exit
%% The forms blob for compile is `[{Base, Forms, SourcePath}, …]` where Base is a path
%% without the `.beam` suffix (see eel/etf.py).

-define(VERSION, "5").

main([]) ->
    loop(0);
main(["--pp", Path]) ->
    case pp_file(Path) of
        {ok, Text} ->
            io:put_chars(Text),
            halt(0);
        {error, Text} ->
            io:format(standard_error, "~ts~n", [Text]),
            halt(1)
    end;
main(Args) ->
    io:format(standard_error, "usage: eel_compile.escript [--pp FILE]~n", []),
    io:format(standard_error, "unexpected arguments: ~p~n", [Args]),
    halt(2).

loop(Compiled) ->
    case io:get_line("") of
        eof ->
            halt(0);
        Line ->
            case handle(Line, Compiled) of
                {reply, Text, N} ->
                    io:put_chars(Text),
                    loop(N);
                {reply_and_stop, Text, _N} ->
                    io:put_chars(Text),
                    halt(0)
            end
    end.

handle(Line, Compiled) ->
    case parse_request(Line) of
        {compile, Path, ErlFlag} ->
            case compile_jobs(Path, ErlFlag) of
                ok -> {reply, "OK\n", Compiled + 1};
                {error, Text} -> {reply, error_line(Text), Compiled}
            end;
        {runtime, SrcPath, EbinDir} ->
            case compile_runtime(SrcPath, EbinDir) of
                ok -> {reply, "OK\n", Compiled};
                {error, Text} -> {reply, error_line(Text), Compiled}
            end;
        {pp, Path} ->
            case pp_file(Path) of
                {ok, Text} -> {reply, ok_line(Text), Compiled};
                {error, Text} -> {reply, error_line(Text), Compiled}
            end;
        ping ->
            {reply, ok_line(io_lib:format("version=~ts compiled=~p",
                                          [?VERSION, Compiled])), Compiled};
        stop ->
            {reply_and_stop, "OK\n", Compiled};
        error ->
            {reply, error_line("bad request"), Compiled}
    end.

parse_request(Line) ->
    case erl_scan:string(chars(Line)) of
        {ok, Tokens, _} ->
            case erl_parse:parse_term(Tokens) of
                {ok, {compile, Path, ErlFlag}} when is_list(Path) -> {compile, Path, ErlFlag};
                {ok, {runtime, SrcPath, EbinDir}} when is_list(SrcPath), is_list(EbinDir) ->
                    {runtime, SrcPath, EbinDir};
                {ok, {pp, Path}} when is_list(Path) -> {pp, Path};
                {ok, {ping}} -> ping;
                {ok, {stop}} -> stop;
                _ -> error
            end;
        {error, _, _} ->
            error
    end.

chars(Line) when is_binary(Line) -> binary_to_list(Line);
chars(Line) -> Line.

ok_line(Text) ->
    "OK " ++ base64:encode_to_string(unicode:characters_to_binary(Text)) ++ "\n".

error_line(Text) ->
    "ERR " ++ base64:encode_to_string(unicode:characters_to_binary(Text)) ++ "\n".

%% --- compilation ---

compile_jobs(EtfPath, ErlFlag) ->
    case read_etf(EtfPath) of
        {ok, Jobs} when is_list(Jobs) -> compile_all(Jobs, ErlFlag);
        {ok, _} -> {error, "cannot decode forms"};
        {error, Text} -> {error, Text}
    end.

read_etf(EtfPath) ->
    case file:read_file(EtfPath) of
        {ok, Blob} ->
            try binary_to_term(Blob) of
                Term -> {ok, Term}
            catch
                _:_ -> {error, "cannot decode forms"}
            end;
        {error, Reason} ->
            {error, io_lib:format("cannot read forms: ~p", [Reason])}
    end.

compile_all(Jobs, ErlFlag) ->
    compile_each(Jobs, ErlFlag).

compile_runtime(SrcPath, EbinDir) ->
    case compile:file(SrcPath, [return, debug_info, {outdir, EbinDir}]) of
        {ok, _Mod} -> ok;
        {ok, _Mod, _Warnings} -> ok;
        {error, Errors, _Warnings} ->
            {error, format_errors(SrcPath, Errors)};
        error ->
            {error, io_lib:format("~ts: compilation failed", [SrcPath])}
    end.

compile_each([], _ErlFlag) ->
    ok;
compile_each([{Base, Forms, Source} | Rest], ErlFlag) ->
    Options = [
        return_errors,
        return_warnings,
        debug_info,
        no_auto_import,
        nowarn_unused_vars,
        nowarn_unused_function,
        nowarn_nomatch,
        nowarn_shadow_vars,
        nowarn_ignored,
        {source, Source}
    ],
    case compile:forms(Forms, Options) of
        {ok, _Mod, Binary} ->
            continue(Rest, ErlFlag, write(Base, Binary, Forms, ErlFlag));
        {ok, _Mod, Binary, _Warnings} ->
            continue(Rest, ErlFlag, write(Base, Binary, Forms, ErlFlag));
        {error, Errors, _Warnings} ->
            {error, format_errors(Source, Errors)};
        _Other ->
            {error, io_lib:format("~ts: compilation failed", [Source])}
    end.

continue(Rest, ErlFlag, ok) ->
    compile_each(Rest, ErlFlag);
continue(_Rest, _ErlFlag, {error, Text}) ->
    {error, Text}.

write(Base, Binary, Forms, ErlFlag) ->
    case file:write_file(Base ++ ".beam", Binary) of
        ok when ErlFlag ->
            case file:write_file(Base ++ ".erl", [erl_pp:form(Form) || Form <- Forms]) of
                ok -> ok;
                {error, Reason} -> {error, io_lib:format("cannot write ~ts.erl: ~p", [Base, Reason])}
            end;
        ok ->
            ok;
        {error, Reason} ->
            {error, io_lib:format("cannot write ~ts.beam: ~p", [Base, Reason])}
    end.

pp_file(EtfPath) ->
    case read_etf(EtfPath) of
        {ok, Forms} when is_list(Forms) ->
            try
                Text = unicode:characters_to_binary([erl_pp:form(Form) || Form <- Forms]),
                {ok, Text}
            catch
                _:Reason -> {error, io_lib:format("cannot format forms: ~p", [Reason])}
            end;
        {ok, _} -> {error, "cannot decode forms"};
        {error, Text} -> {error, Text}
    end.

format_errors(Source, [{_File, Problems} | _]) ->
    [format_problem(Source, P) || P <- Problems];
format_errors(Source, _) ->
    [io_lib:format("~ts: compilation failed~n", [Source])].

format_problem(Source, {Location, Module, Description}) ->
    io_lib:format("~ts:~p: the generated Erlang was rejected — this is a compiler bug (~ts)~n",
                  [Source, line_of(Location), describe(Module, Description)]).

line_of({Line, _Column}) -> Line;
line_of(Line) when is_integer(Line) -> Line;
line_of(_) -> 1.

describe(erl_lint, {undefined_function, {Name, Arity}}) ->
    io_lib:format("undefined function ~ts/~p", [Name, Arity]);
describe(erl_lint, {unsafe_var, Name, Where}) ->
    io_lib:format("unsafe variable ~ts in ~p", [Name, Where]);
describe(erl_lint, {unbound_var, Name}) ->
    io_lib:format("unbound variable ~ts", [Name]);
describe(compile, {crash, Module, Kind, _Stack}) ->
    io_lib:format("internal Erlang compiler error (~p:~p)", [Module, Kind]);
describe(Module, Description) ->
    io_lib:format("~p: ~p", [Module, Description]).
