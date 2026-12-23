#!/usr/bin/env escript
%%! -noshell -noinput
%% Binary ETF frame compile helper over raw stream open_port({fd, 0, 1}, [binary, eof])
%% with explicit 4-byte BE length framing in Erlang (no {packet, 4} driver).
%% Requests: {ReqId, compile, EtfPath, ErlBool} | {ReqId, runtime, SrcPath, EbinDir} | {ReqId, pp, EtfPath}.
%% Replies: {reply, ReqId, ok | error, PayloadBin, <<>>} via port_command from port owner.

-define(MAX_FRAME_BYTES, (512 * 1024 * 1024)).

main([]) ->
    logger:remove_handler(default),
    ok = logger:add_handler(default, logger_std_h, #{config => #{type => {device, standard_error}}}),
    application:ensure_all_started(compiler),
    Port = erlang:open_port({fd, 0, 1}, [binary, eof]),
    loop(Port, <<>>),
    halt(0).

loop(Port, Buf) ->
    receive
        {Port, {data, Data}} ->
            case drain_requests(Port, <<Buf/binary, Data/binary>>) of
                {ok, Rest} ->
                    loop(Port, Rest);
                fatal ->
                    try erlang:port_close(Port) catch _:_ -> ok end,
                    halt(2)
            end;
        {Port, eof} ->
            try erlang:port_close(Port) catch _:_ -> ok end,
            halt(0);
        {Port, closed} ->
            halt(0)
    end.

drain_requests(Port, <<Len:32/big, _/binary>> = Buf) ->
    if
        Len =:= 0 orelse Len > ?MAX_FRAME_BYTES ->
            fatal;
        byte_size(Buf) >= 4 + Len ->
            <<_:32/big, Body:Len/binary, Tail/binary>> = Buf,
            case decode_req(Body) of
                {ok, ReplyTerm} ->
                    ReplyBin = term_to_binary(ReplyTerm),
                    port_command(Port, <<(byte_size(ReplyBin)):32/big, ReplyBin/binary>>),
                    drain_requests(Port, Tail);
                fatal ->
                    fatal
            end;
        true ->
            {ok, Buf}
    end;
drain_requests(_Port, Buf) ->
    {ok, Buf}.

decode_req(Bin) ->
    try binary_to_term(Bin) of
        {ReqId, compile, EtfPath, ErlBool}
          when is_integer(ReqId), is_list(EtfPath),
               (ErlBool =:= true orelse ErlBool =:= false) ->
            case compile_jobs(EtfPath, ErlBool) of
                ok -> {ok, {reply, ReqId, ok, <<>>, <<>>}};
                {error, Text} -> {ok, {reply, ReqId, error, to_utf8_bin(Text), <<>>}}
            end;
        {ReqId, runtime, SrcPath, EbinDir}
          when is_integer(ReqId), is_list(SrcPath), is_list(EbinDir) ->
            case compile_runtime(SrcPath, EbinDir) of
                ok -> {ok, {reply, ReqId, ok, <<>>, <<>>}};
                {error, Text} -> {ok, {reply, ReqId, error, to_utf8_bin(Text), <<>>}}
            end;
        {ReqId, pp, EtfPath} when is_integer(ReqId), is_list(EtfPath) ->
            case pp_file(EtfPath) of
                {ok, TextBin} -> {ok, {reply, ReqId, ok, to_utf8_bin(TextBin), <<>>}};
                {error, Text} -> {ok, {reply, ReqId, error, to_utf8_bin(Text), <<>>}}
            end;
        T when is_tuple(T), tuple_size(T) >= 1, is_integer(element(1, T)) ->
            {ok, {reply, element(1, T), error, <<"bad request">>, <<>>}};
        _ ->
            fatal
    catch
        _:_ -> fatal
    end.

to_utf8_bin(B) when is_binary(B) -> B;
to_utf8_bin(T) -> unicode:characters_to_binary(T).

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
