#!/usr/bin/env escript
%%! -noshell
%% Compiling eel Erlang abstract forms (see specs/architecture.md).
%%
%% Two modes:
%%   escript eel_compile.escript
%%       stdin loop: a request per line, a reply per line (an escript inside a Python process)
%%   escript eel_compile.escript --daemon <SocketPath> <PidFile> <Build>
%%       daemon: listens on a unix socket until {stop} arrives — or until no client has been
%%       served for the idle period (30 minutes; EEL_DAEMON_IDLE_MS overrides it), when
%%       it removes its socket and pid file — only while they are still its own — and
%%       exits. <Build> is the fingerprint of the compiler the daemon was started for —
%%       `ping` reports it back, so a client of another build restarts the daemon instead
%%       of reusing stale code.
%%
%% The daemon is detached from the command that started it: every `eel` command is a fresh
%% Python process, and they all reuse this one Erlang VM. Nothing watches a parent — the
%% idle exit is what keeps a forgotten daemon from staying forever.
%%
%% Requests (Erlang terms, one per line):
%%   {compile, EtfPath, ErlFlag}.  → OK | ERR <base64 of the text>
%%   {runtime, SrcPath, EbinDir}.  → OK | ERR <base64 of the text>  (eel_rt.erl → eel_rt.beam)
%%   {ping}.                       → OK <base64 "version=… compiled=… build=…">
%%   {stop}.                       → OK, remove the socket and exit (daemon mode only)
%% The forms are an ETF blob `[{Base, Forms, SourcePath}, …]` (see eel/etf.py).

-define(PROTOCOL, "2").

-define(IDLE_MS, 30 * 60 * 1000).

main([]) ->
    loop(0);
main(["--daemon", SocketPath, PidFile, Build]) ->
    daemon(SocketPath, PidFile, Build);
main(Args) ->
    io:format(standard_error, "usage: eel_compile.escript [--daemon SOCKET PIDFILE BUILD]~n", []),
    io:format(standard_error, "unexpected arguments: ~p~n", [Args]),
    halt(2).

%% --- stdin mode ---

loop(Compiled) ->
    loop_step(Compiled, fun loop/1).

loop_step(Compiled, Next) ->
    case io:get_line("") of
        eof ->
            halt(0);
        Line ->
            case handle(Line, "stdin", Compiled) of
                {reply, Text, N} ->
                    io:put_chars(Text),
                    Next(N);
                {reply_and_stop, Text, _N} ->
                    io:put_chars(Text),
                    halt(0)
            end
    end.

%% --- daemon mode ---

%% No client for this long: the daemon removes its files and exits.
%% (no `catch ...`: OTP 29 warns about it, and a warning on stdout is a broken protocol)
idle_ms() ->
    try list_to_integer(os:getenv("EEL_DAEMON_IDLE_MS", "")) of
        Ms when Ms >= 0 -> Ms;
        _ -> ?IDLE_MS
    catch
        _:_ -> ?IDLE_MS
    end.

daemon(SocketPath, PidFile, Build) ->
    Options = [
        {ifaddr, {local, SocketPath}},
        binary,
        {packet, line},
        {active, false},
        {reuseaddr, true},
        {backlog, 16}
    ],
    case gen_tcp:listen(0, Options) of
        {ok, Listen} ->
            filelib:ensure_dir(PidFile),
            ok = file:write_file(PidFile, os:getpid()),
            accept(Listen, SocketPath, PidFile, Build, 0, now_ms());
        {error, Reason} ->
            io:format(standard_error, "cannot listen on ~ts: ~p~n", [SocketPath, Reason]),
            file:delete(PidFile),
            halt(2)
    end.

now_ms() ->
    erlang:monotonic_time(millisecond).

%% The idle clock starts when the last client was *served*: a request may take long (a big
%% build), and that time is work, not idleness.
accept(Listen, SocketPath, PidFile, Build, Compiled, Served) ->
    Limit = idle_ms(),
    Idle = now_ms() - Served,
    if Idle >= Limit ->
            io:format(standard_error, "idle for ~p ms, exiting~n", [Idle]),
            leave(Listen, SocketPath, PidFile);
       true ->
            case gen_tcp:accept(Listen, Limit - Idle) of
                {ok, Socket} ->
                    case serve(Socket, Build, Compiled) of
                        {stop, _} ->
                            leave(Listen, SocketPath, PidFile);
                        Next ->
                            accept(Listen, SocketPath, PidFile, Build, Next, now_ms())
                    end;
                {error, _} ->
                    accept(Listen, SocketPath, PidFile, Build, Compiled, Served)
            end
    end.

%% The socket and the pid file go only when they are still ours: a daemon that was busy
%% while a client gave up on it may find another one in its place.
leave(Listen, SocketPath, PidFile) ->
    gen_tcp:close(Listen),
    Me = list_to_binary(os:getpid()),
    case file:read_file(PidFile) of
        {ok, Me} ->
            file:delete(SocketPath),
            file:delete(PidFile);
        _ ->
            ok
    end,
    halt(0).

serve(Socket, Build, Compiled) ->
    case gen_tcp:recv(Socket, 0, 60000) of
        {ok, Line} ->
            case handle(Line, Build, Compiled) of
                {reply, Text, Next} ->
                    gen_tcp:send(Socket, Text),
                    serve(Socket, Build, Next);
                {reply_and_stop, Text, Next} ->
                    gen_tcp:send(Socket, Text),
                    gen_tcp:close(Socket),
                    {stop, Next}
            end;
        {error, _} ->
            gen_tcp:close(Socket),
            Compiled
    end.

%% --- requests ---

handle(Line, Build, Compiled) ->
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
        ping ->
            {reply, ok_line(io_lib:format("version=~ts compiled=~p build=~ts",
                                          [?PROTOCOL, Compiled, Build])), Compiled};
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
                {ok, {ping}} -> ping;
                {ok, {stop}} -> stop;
                _ -> error
            end;
        {error, _, _} ->
            error
    end.

%% stdin mode yields a string, the socket a binary
chars(Line) when is_binary(Line) -> binary_to_list(Line);
chars(Line) -> Line.

ok_line(Text) ->
    "OK " ++ base64:encode_to_string(unicode:characters_to_binary(Text)) ++ "\n".

error_line(Text) ->
    "ERR " ++ base64:encode_to_string(unicode:characters_to_binary(Text)) ++ "\n".

%% --- compilation ---

compile_jobs(EtfPath, ErlFlag) ->
    case file:read_file(EtfPath) of
        {ok, Blob} ->
            try binary_to_term(Blob) of
                Jobs when is_list(Jobs) -> compile_all(Jobs, ErlFlag)
            catch
                _:_ -> {error, "cannot decode forms"}
            end;
        {error, Reason} ->
            {error, io_lib:format("cannot read forms: ~p", [Reason])}
    end.

compile_all(Jobs, ErlFlag) ->
    compile_each(Jobs, ErlFlag).

%% The runtime is plain Erlang source: compile it into the project's ebin.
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
    %% no report_*: stdout/the socket is the protocol channel, errors come back as data
    Options = [return, debug_info, {source, Source}],
    case compile:forms(Forms, Options) of
        {ok, _Mod, Binary} ->
            continue(Rest, ErlFlag, write(Base, Binary, Forms, ErlFlag));
        {ok, _Mod, Binary, _Warnings} ->
            continue(Rest, ErlFlag, write(Base, Binary, Forms, ErlFlag));
        {error, Errors, _Warnings} ->
            %% the error contract: `path:line: text`, never a term dump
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
