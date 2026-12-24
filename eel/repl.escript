#!/usr/bin/env escript
%%! +D -noshell -noinput
%% Persistent eel REPL over binary ETF frames (spec.md §7.1, §21):
%% loopback TCP socket (gen_tcp {packet, 4}) — avoids Windows fd-pipe CR translation.
%% Requests (flat tuples, ReqId first):
%%   {ReqId, cell, CellsDir, Forms, Removals, Commit[, CellIdBin[, SnapNames]]}
%%   {ReqId, compile_cell, CellsDir, Forms, Removals, Commit[, CellIdBin[, SnapNames]]}
%%   {ReqId, run_cell, SlotIndex}
%%   {ReqId, inspect_cell, CellIdBin, SnapNames, LiveNames}
%%   {ReqId, pp, Form}
%%   {IntReqId, interrupt}
%% Replies: {reply, ReqId, ok | error, Payload, Printed} — all via the Reader port owner.

-define(CELL_COLLECTOR_MAX_BYTES, (64 * 1024 * 1024)).

-record(st, {
    reader,
    bindings,
    pool,
    k,
    next_slot = 0,
    slots = #{},
    snapshots = #{},
    collector = undefined,
    worker = undefined,
    mon = undefined,
    cell_req = undefined,
    cell_id = <<>>,
    snap_names = [],
    commit = true,
    removals = []
}).

main([RuntimeDir, KStr, TcpPortStr]) ->
    logger:remove_handler(default),
    ok = logger:add_handler(default, logger_std_h, #{config => #{type => {device, standard_error}}}),
    {ok, _} = application:ensure_all_started(compiler),
    RuntimeAbs = filename:absname(RuntimeDir),
    true = code:add_patha(RuntimeAbs),
    case code:ensure_loaded(eel_rt) of
        {module, eel_rt} -> ok;
        _ ->
            io:format(standard_error, "cannot load eel_rt from ~ts~n", [RuntimeAbs]),
            halt(3)
    end,
    K = list_to_integer(KStr),
    case K >= 1 of
        true -> ok;
        false ->
            io:format(standard_error, "pool size must be >= 1~n", []),
            halt(2)
    end,
    Pool = list_to_tuple([list_to_atom("eel_cell_slot_" ++ integer_to_list(I)) || I <- lists:seq(0, K - 1)]),
    Session = self(),
    Reader = spawn(fun() -> reader_proc(Session, TcpPortStr) end),
    _Sock = receive
        {port_ready, Reader, S0} -> S0;
        {port_failed, Reader} ->
            io:format(standard_error, "gen_tcp loopback connect failed~n", []),
            halt(3)
    after 10000 ->
        io:format(standard_error, "gen_tcp loopback connect timeout~n", []),
        halt(3)
    end,
    St = #st{reader = Reader, bindings = erl_eval:new_bindings(), pool = Pool, k = K},
    idle_loop(St).

%% --- Reader process: sole owner of TcpSock (receives {tcp, ...} and sends gen_tcp:send) ---

reader_proc(Session, TcpPortStr) ->
    process_flag(trap_exit, true),
    try gen_tcp:connect({127, 0, 0, 1}, list_to_integer(TcpPortStr), [binary, {packet, 4}], 10000) of
        {ok, Sock} ->
            Session ! {port_ready, self(), Sock},
            reader_loop(Sock, Session)
    catch
        _:_ ->
            Session ! {port_failed, self()},
            ok
    end.

reader_loop(Sock, Session) ->
    receive
        {tcp, Sock, Bin} ->
            case decode_incoming(Bin) of
                {interrupt, IntId} ->
                    Session ! {interrupt_req, IntId},
                    reader_loop(Sock, Session);
                {call, Term} ->
                    Session ! {call_req, Term},
                    reader_loop(Sock, Session);
                bad ->
                    Session ! {port_fatal},
                    gen_tcp:close(Sock),
                    ok
            end;
        {write_frame, Payload} when is_binary(Payload) ->
            _ = gen_tcp:send(Sock, Payload),
            reader_loop(Sock, Session);
        {tcp_closed, Sock} ->
            Session ! {port_eof},
            ok;
        {tcp_error, Sock, _Reason} ->
            Session ! {port_eof},
            ok;
        {'EXIT', Sock, _Reason} ->
            Session ! {port_eof},
            ok
    end.

decode_incoming(Bin) ->
    try binary_to_term(Bin) of
        {IntId, interrupt} when is_integer(IntId) -> {interrupt, IntId};
        T when is_tuple(T), tuple_size(T) >= 2, is_integer(element(1, T)) -> {call, T};
        _ -> bad
    catch
        _:_ -> bad
    end.

send_reply(#st{reader = Reader}, ReplyTuple) ->
    Reader ! {write_frame, term_to_binary(ReplyTuple)},
    ok.

%% --- Session idle ---

idle_loop(St) ->
    receive
        {interrupt_req, IntId} ->
            send_reply(St, {reply, IntId, ok, no_cell, <<>>}),
            idle_loop(St);
        {call_req, Term} ->
            handle_call_idle(St, Term);
        {cell_done, _, _, _} ->
            idle_loop(St);
        {'DOWN', _, process, _, _} ->
            idle_loop(St);
        {port_eof} ->
            halt(0);
        {port_fatal} ->
            halt(2)
    end.

handle_call_idle(St, {ReqId, pp, Form}) ->
    Text = try unicode:characters_to_binary(erl_pp:expr(Form))
           catch _:_ ->
               try unicode:characters_to_binary(erl_pp:form(Form))
               catch _:_ -> <<"pp failed">> end
           end,
    send_reply(St, {reply, ReqId, ok, Text, <<>>}),
    idle_loop(St);

handle_call_idle(St, {ReqId, compile_cell, CellsDir, Forms, Removals, Commit})
  when is_list(CellsDir), is_list(Forms), is_list(Removals),
       (Commit =:= true orelse Commit =:= false) ->
    handle_compile_cell(St, ReqId, CellsDir, Forms, Removals, Commit, <<>>, []);

handle_call_idle(St, {ReqId, compile_cell, CellsDir, Forms, Removals, Commit, CellIdBin})
  when is_list(CellsDir), is_list(Forms), is_list(Removals),
       (Commit =:= true orelse Commit =:= false), is_binary(CellIdBin) ->
    handle_compile_cell(St, ReqId, CellsDir, Forms, Removals, Commit, CellIdBin, []);

handle_call_idle(St, {ReqId, compile_cell, CellsDir, Forms, Removals, Commit, CellIdBin, SnapNames})
  when is_list(CellsDir), is_list(Forms), is_list(Removals),
       (Commit =:= true orelse Commit =:= false), is_binary(CellIdBin), is_list(SnapNames) ->
    handle_compile_cell(St, ReqId, CellsDir, Forms, Removals, Commit, CellIdBin, SnapNames);

handle_call_idle(St, {ReqId, cell, CellsDir, Forms, Removals, Commit})
  when is_list(CellsDir), is_list(Forms), is_list(Removals),
       (Commit =:= true orelse Commit =:= false) ->
    handle_cell(St, ReqId, CellsDir, Forms, Removals, Commit, <<>>, []);

handle_call_idle(St, {ReqId, cell, CellsDir, Forms, Removals, Commit, CellIdBin})
  when is_list(CellsDir), is_list(Forms), is_list(Removals),
       (Commit =:= true orelse Commit =:= false), is_binary(CellIdBin) ->
    handle_cell(St, ReqId, CellsDir, Forms, Removals, Commit, CellIdBin, []);

handle_call_idle(St, {ReqId, cell, CellsDir, Forms, Removals, Commit, CellIdBin, SnapNames})
  when is_list(CellsDir), is_list(Forms), is_list(Removals),
       (Commit =:= true orelse Commit =:= false), is_binary(CellIdBin), is_list(SnapNames) ->
    handle_cell(St, ReqId, CellsDir, Forms, Removals, Commit, CellIdBin, SnapNames);

handle_call_idle(St, {ReqId, run_cell, SlotIndex}) when is_integer(SlotIndex) ->
    K = St#st.k,
    case (SlotIndex >= 0 andalso SlotIndex < K) andalso maps:is_key(SlotIndex, St#st.slots) of
        true ->
            {Mod, Args, Removals, Commit, CellIdBin, SnapNames} = maps:get(SlotIndex, St#st.slots),
            start_cell_worker(St, ReqId, Mod, Args, Removals, Commit, CellIdBin, SnapNames);
        false ->
            Msg = unicode:characters_to_binary(io_lib:format("no loaded cell for slot ~p", [SlotIndex])),
            send_reply(St, {reply, ReqId, error, Msg, <<>>}),
            idle_loop(St)
    end;

handle_call_idle(St, {ReqId, inspect_cell, CellIdBin, SnapNames, LiveNames})
  when is_binary(CellIdBin), is_list(SnapNames), is_list(LiveNames) ->
    case lists:all(fun is_atom/1, SnapNames) andalso lists:all(fun is_atom/1, LiveNames) of
        false ->
            send_reply(St, {reply, ReqId, error, <<"bad request">>, <<>>}),
            idle_loop(St);
        true ->
            SnapMap = case CellIdBin of
                <<>> -> #{};
                _ -> maps:get(CellIdBin, St#st.snapshots, #{})
            end,
            SnapPairs = inspect_pairs(SnapNames, fun(N) -> maps:find(N, SnapMap) end),
            LivePairs = inspect_pairs(LiveNames, fun(N) -> erl_eval:binding(N, St#st.bindings) end),
            send_reply(St, {reply, ReqId, ok, {SnapPairs, LivePairs}, <<>>}),
            idle_loop(St)
    end;

handle_call_idle(St, Term) ->
    send_reply(St, {reply, element(1, Term), error, <<"bad request">>, <<>>}),
    idle_loop(St).

handle_compile_cell(St, ReqId, CellsDir, Forms, Removals, Commit, CellIdBin, SnapNames) ->
    case lists:all(fun is_atom/1, SnapNames) of
        false ->
            send_reply(St, {reply, ReqId, error, <<"bad request">>, <<>>}),
            idle_loop(St);
        true ->
            case extract_cell_parts(Forms) of
                {ok, Clause, _Params, Args, Arity} ->
                    case compile_into_slot(St, CellsDir, Clause, Arity) of
                        {ok, SlotIdx, SourcePath, Mod} ->
                            NewSlots = maps:put(SlotIdx, {Mod, Args, Removals, Commit, CellIdBin, SnapNames}, St#st.slots),
                            St2 = St#st{slots = NewSlots, next_slot = (SlotIdx + 1) rem St#st.k},
                            Payload = {SlotIdx, unicode:characters_to_binary(SourcePath), Mod},
                            send_reply(St2, {reply, ReqId, ok, Payload, <<>>}),
                            idle_loop(St2);
                        {error, ReasonBin} ->
                            send_reply(St, {reply, ReqId, error, ReasonBin, <<>>}),
                            idle_loop(St)
                    end;
                {error, BadBin} ->
                    send_reply(St, {reply, ReqId, error, BadBin, <<>>}),
                    idle_loop(St)
            end
    end.

handle_cell(St, ReqId, CellsDir, Forms, Removals, Commit, CellIdBin, SnapNames) ->
    case lists:all(fun is_atom/1, SnapNames) of
        false ->
            send_reply(St, {reply, ReqId, error, <<"bad request">>, <<>>}),
            idle_loop(St);
        true ->
            case extract_cell_parts(Forms) of
                {ok, Clause, _Params, Args, Arity} ->
                    case compile_into_slot(St, CellsDir, Clause, Arity) of
                        {ok, SlotIdx, _SourcePath, Mod} ->
                            St2 = St#st{next_slot = (SlotIdx + 1) rem St#st.k},
                            start_cell_worker(St2, ReqId, Mod, Args, Removals, Commit, CellIdBin, SnapNames);
                        {error, ReasonBin} ->
                            send_reply(St, {reply, ReqId, error, ReasonBin, <<>>}),
                            idle_loop(St)
                    end;
                {error, BadBin} ->
                    send_reply(St, {reply, ReqId, error, BadBin, <<>>}),
                    idle_loop(St)
            end
    end.

inspect_pairs(Names, Finder) ->
    lists:foldr(fun(N, Acc) ->
        case Finder(N) of
            {ok, V} -> [{N, format_inspect_value(V)} | Acc];
            {value, V} -> [{N, format_inspect_value(V)} | Acc];
            _ -> Acc
        end
    end, [], Names).

%% Snapshot input map built inside session from pre-commit Bindings: values are the exact
%% terms already in session's Bindings heap (erl_eval:binding/2 returns pointers, no copy).
snapshot_input_map(Names, Bindings) ->
    Pairs = lists:foldr(fun(N, Acc) ->
        case erl_eval:binding(N, Bindings) of
            {value, V} -> [{N, V} | Acc];
            _ -> Acc
        end
    end, [], Names),
    maps:from_list(Pairs).

%% --- Start worker and busy loop ---

start_cell_worker(St, CellReqId, Mod, Args, Removals, Commit, CellIdBin, SnapNames) ->
    Collector = start_collector(?CELL_COLLECTOR_MAX_BYTES),
    BindingsSnapshot = St#st.bindings,
    Session = self(),
    {Worker, MonRef} = spawn_monitor(fun() ->
        cell_worker(Session, CellReqId, Mod, Args, BindingsSnapshot, Collector)
    end),
    St2 = St#st{
        worker = Worker, mon = MonRef, collector = Collector, cell_req = CellReqId,
        cell_id = CellIdBin, snap_names = SnapNames, commit = Commit, removals = Removals
    },
    busy_loop(St2).

busy_loop(St = #st{worker = Worker, mon = MonRef, cell_req = CellReqId, collector = Col}) ->
    receive
        {interrupt_req, IntId} ->
            exit(Worker, kill),
            erlang:demonitor(MonRef, [flush]),
            Printed = take_and_passivate(Col),
            send_reply(St, {reply, CellReqId, error, <<"interrupted">>, Printed}),
            send_reply(St, {reply, IntId, ok, interrupted, <<>>}),
            idle_loop(clear_busy(St));
        {cell_done, Pid, DoneReqId, Result} when Pid =:= Worker, DoneReqId =:= CellReqId ->
            erlang:demonitor(MonRef, [flush]),
            Printed = take_and_passivate(Col),
            finish_cell_result(St, Result, Printed);
        {'DOWN', MRef, process, Pid, Reason} when MRef =:= MonRef, Pid =:= Worker ->
            Printed = take_and_passivate(Col),
            Payload = to_utf8_bin(io_lib:format("{exit, ~p}", [Reason])),
            send_reply(St, {reply, CellReqId, error, Payload, Printed}),
            idle_loop(clear_busy(St));
        {port_eof} ->
            exit(Worker, kill),
            erlang:demonitor(MonRef, [flush]),
            halt(0);
        {port_fatal} ->
            exit(Worker, kill),
            erlang:demonitor(MonRef, [flush]),
            halt(2)
    end.

clear_busy(St) ->
    St#st{worker = undefined, mon = undefined, collector = undefined,
          cell_req = undefined, cell_id = <<>>, snap_names = [], commit = true, removals = []}.

finish_cell_result(St, Result, Printed) ->
    CellReqId = St#st.cell_req,
    BindingsBefore = St#st.bindings,
    case Result of
        {ok_value, Value, Pairs} ->
            NewBindings = case St#st.commit of
                true -> apply_bindings(BindingsBefore, St#st.removals, Pairs);
                false -> BindingsBefore
            end,
            NewSnapshots = case {St#st.commit, St#st.cell_id} of
                {true, IdBin} when is_binary(IdBin), IdBin =/= <<>> ->
                    InputMap = snapshot_input_map(St#st.snap_names, BindingsBefore),
                    maps:put(IdBin, InputMap, St#st.snapshots);
                _ ->
                    St#st.snapshots
            end,
            ReprBin = try eel_rt:repr(Value) catch _:_ -> <<"undefined">> end,
            send_reply(St, {reply, CellReqId, ok, ReprBin, Printed}),
            idle_loop((clear_busy(St))#st{bindings = NewBindings, snapshots = NewSnapshots});
        {error_value, Mod, Class, Reason, Stack} ->
            Payload = format_error_reason(Mod, Class, Reason, Stack),
            send_reply(St, {reply, CellReqId, error, Payload, Printed}),
            idle_loop(clear_busy(St));
        Other ->
            Payload = to_utf8_bin(io_lib:format("~p", [{unexpected_worker_result, Other}])),
            send_reply(St, {reply, CellReqId, error, Payload, Printed}),
            idle_loop(clear_busy(St))
    end.

apply_bindings(Bindings, Removals, Pairs) ->
    B1 = lists:foldl(fun(Name, Acc) -> erl_eval:del_binding(Name, Acc) end, Bindings, Removals),
    lists:foldl(fun({N, V}, Acc) -> erl_eval:add_binding(N, V, Acc) end, B1, Pairs).

cell_worker(Session, CellReqId, Mod, Args, Bindings, Collector) ->
    erlang:group_leader(Collector, self()),
    Result =
        try
            ArgValues = [arg_value(Arg, Bindings) || Arg <- Args],
            Raw = erlang:apply(Mod, run, ArgValues),
            case Raw of
                {eel_cell, Value, Pairs} when is_list(Pairs) -> {ok_value, Value, Pairs};
                Other -> {ok_value, Other, []}
            end
        catch
            Class:Reason:Stack -> {error_value, Mod, Class, Reason, Stack}
        end,
    Session ! {cell_done, self(), CellReqId, Result},
    ok.

arg_value(Arg, Bindings) ->
    {value, Value, _} = erl_eval:expr(Arg, Bindings),
    Value.

extract_cell_parts(Forms) ->
    try Forms of
        [{call, _L, {'fun', _FL, {clauses, [Clause]}}, Args}] ->
            case Clause of
                {clause, _CL, Params, _Guard, _Body} when is_list(Args), is_list(Params) ->
                    {ok, Clause, Params, Args, erlang:length(Params)};
                _ -> {error, <<"bad cell clause">>}
            end;
        _ ->
            {error, <<"bad cell forms">>}
    catch
        _:_ -> {error, <<"bad cell forms">>}
    end.

build_module_forms(Mod, Clause, Arity) ->
    [
        {attribute, 1, module, Mod},
        {attribute, 1, compile, [no_auto_import, nowarn_ignored, nowarn_unused_vars,
                                 nowarn_unused_function, nowarn_nomatch, inline]},
        {attribute, 1, export, [{run, Arity}]},
        {function, element(2, Clause), run, Arity, [Clause]}
    ].

compile_into_slot(St, CellsDir, Clause, Arity) ->
    try_slots(St#st.k, St#st.next_slot, St#st.k, St#st.pool, CellsDir, Clause, Arity).

try_slots(0, _Idx, _K, _Pool, _CellsDir, _Clause, _Arity) ->
    {error, <<"code version pool exhausted: all module slots are held by live processes or functions; stop old processes or restart the kernel">>};
try_slots(Left, Idx, K, Pool, CellsDir, Clause, Arity) ->
    SlotIdx = Idx rem K,
    Mod = element(SlotIdx + 1, Pool),
    CanTry = case code:is_loaded(Mod) of
        false -> true;
        _ -> code:soft_purge(Mod)
    end,
    case CanTry of
        false ->
            try_slots(Left - 1, Idx + 1, K, Pool, CellsDir, Clause, Arity);
        true ->
            SourcePath = filename:join(CellsDir, "eel_cell_slot_" ++ integer_to_list(SlotIdx) ++ ".eel"),
            ModuleForms = build_module_forms(Mod, Clause, Arity),
            Options = [return, debug_info, beam_debug_info, beam_debug_stack, {source, SourcePath}],
            case compile:forms(ModuleForms, Options) of
                {ok, Mod, Binary} when is_binary(Binary) ->
                    load_or_retry(try_load_binary(Mod, SourcePath, Binary),
                                  Left, Idx, K, Pool, CellsDir, Clause, Arity, SlotIdx, SourcePath, Mod);
                {ok, Mod, Binary, _Warnings} when is_binary(Binary) ->
                    load_or_retry(try_load_binary(Mod, SourcePath, Binary),
                                  Left, Idx, K, Pool, CellsDir, Clause, Arity, SlotIdx, SourcePath, Mod);
                {error, Errors, _Warnings} ->
                    {error, to_utf8_bin(io_lib:format("cell compile error: ~p", [Errors]))};
                Other ->
                    {error, to_utf8_bin(io_lib:format("cell compile failed: ~p", [Other]))}
            end
    end.

try_load_binary(Mod, SourcePath, Binary) ->
    try code:load_binary(Mod, SourcePath, Binary) of
        R -> R
    catch
        C:R -> {error, {C, R}}
    end.

load_or_retry({module, Mod}, _Left, _Idx, _K, _Pool, _CellsDir, _Clause, _Arity, SlotIdx, SourcePath, _Mod) ->
    {ok, SlotIdx, SourcePath, Mod};
load_or_retry({error, not_purged}, Left, Idx, K, Pool, CellsDir, Clause, Arity, _SlotIdx, _SP, _Mod) ->
    try_slots(Left - 1, Idx + 1, K, Pool, CellsDir, Clause, Arity);
load_or_retry(Other, _Left, _Idx, _K, _Pool, _CellsDir, _Clause, _Arity, _SlotIdx, _SP, _Mod) ->
    {error, to_utf8_bin(io_lib:format("code load failed: ~p", [Other]))}.

format_error_reason(Mod, Class, Reason, Stack) ->
    Base = io_lib:format("~p", [{Class, Reason}]),
    Suffix = case is_list(Stack) andalso lists:keyfind(Mod, 1, Stack) of
        {Mod, _F, _A, Info} when is_list(Info) ->
            case proplists:get_value(line, Info, undefined) of
                L when is_integer(L), L > 0 -> io_lib:format(" (line ~p)", [L]);
                _ -> []
            end;
        _ -> []
    end,
    to_utf8_bin([Base, Suffix]).

to_utf8_bin(B) when is_binary(B) -> B;
to_utf8_bin(T) ->
    try unicode:characters_to_binary(T) of
        Bin when is_binary(Bin) -> Bin
    catch
        _:_ -> unicode:characters_to_binary(io_lib:format("~p", [T]))
    end.

%% One-line value text for hover hints (spec.md §27.2): fun/<arity> for functions,
%% eel_rt:repr otherwise, CR/LF escaped to \n, at most 512 codepoints with … ellipsis.
format_inspect_value(V) when is_function(V) ->
    {arity, Arity} = erlang:fun_info(V, arity),
    unicode:characters_to_binary([<<"fun/">>, integer_to_binary(Arity)]);
format_inspect_value(V) ->
    Raw = try eel_rt:repr(V) catch _:_ -> unicode:characters_to_binary(io_lib:format("~p", [V])) end,
    Chars0 = case unicode:characters_to_list(Raw) of
        L when is_list(L) -> L;
        _ -> unicode:characters_to_list(unicode:characters_to_binary(io_lib:format("~p", [V])))
    end,
    Chars = case is_list(Chars0) of
        true -> Chars0;
        false -> binary_to_list(Raw)
    end,
    Flat = lists:flatmap(fun(10) -> [92, 110]; (13) -> [92, 110]; (C) -> [C] end, Chars),
    case length(Flat) > 512 of
        true -> unicode:characters_to_binary(lists:sublist(Flat, 511) ++ [16#2026]);
        false -> unicode:characters_to_binary(Flat)
    end.

%% --- Collector (I/O server via group_leader) ---

start_collector(MaxBytes) ->
    spawn(fun() -> collector_loop({[], 0, MaxBytes, false}) end).

collector_loop(State = {BufRev, Bytes, MaxBytes, Passive}) ->
    receive
        {io_request, From, ReplyAs, Req} ->
            {ChunkBin, ReplyVal} = io_text_and_reply(Req),
            From ! {io_reply, ReplyAs, ReplyVal},
            NewState = case State of
                {_B, _S, _M, true} ->
                    State;
                {_, _, _, false} ->
                    case ChunkBin of
                        <<>> -> State;
                        _ -> add_to_ring(BufRev, Bytes, ChunkBin, MaxBytes, Passive)
                    end
            end,
            collector_loop(NewState);
        {finish_out, From, Ref} ->
            case State of
                {_, _, Max, false} ->
                    Bin = iolist_to_binary(lists:reverse(BufRev)),
                    From ! {out_reply, Ref, Bin},
                    collector_loop({[], 0, Max, true});
                {_, _, _Max, true} ->
                    From ! {out_reply, Ref, <<>>},
                    collector_loop(State)
            end
    end.

take_and_passivate(Col) ->
    Ref = make_ref(),
    Col ! {finish_out, self(), Ref},
    receive
        {out_reply, Ref, Bin} when is_binary(Bin) -> Bin
    after 2000 ->
        <<>>
    end.

add_to_ring(BufRev, Size, Bin, MaxBytes, Passive) ->
    Total = Size + byte_size(Bin),
    case Total =< MaxBytes of
        true -> {[Bin | BufRev], Total, MaxBytes, Passive};
        false ->
            Fwd = lists:reverse([Bin | BufRev]),
            Keep = drop_bytes_front(Fwd, Total - MaxBytes),
            {lists:reverse(Keep), byte_size_list(Keep), MaxBytes, Passive}
    end.

byte_size_list(L) -> lists:sum([byte_size(B) || B <- L]).

drop_bytes_front(L, Drop) when Drop =< 0 -> L;
drop_bytes_front([], _Drop) -> [];
drop_bytes_front([H | T], Drop) ->
    HS = byte_size(H),
    case HS > Drop of
        true -> [binary:part(H, Drop, HS - Drop) | T];
        false -> drop_bytes_front(T, Drop - HS)
    end.

io_text_and_reply({put_chars, _Enc, Mod, Fun, ExtraArgs}) when is_atom(Mod), is_atom(Fun), is_list(ExtraArgs) ->
    {safe_apply_chars(Mod, Fun, ExtraArgs), ok};
io_text_and_reply({put_chars, Mod, Fun, ExtraArgs}) when is_atom(Mod), is_atom(Fun), is_list(ExtraArgs) ->
    {safe_apply_chars(Mod, Fun, ExtraArgs), ok};
io_text_and_reply({put_chars, _Enc, Chars}) -> {safe_chars(Chars), ok};
io_text_and_reply({put_chars, Chars}) -> {safe_chars(Chars), ok};
io_text_and_reply({put_string, _Enc, S}) -> {safe_chars(S), ok};
io_text_and_reply({put_string, S}) -> {safe_chars(S), ok};
io_text_and_reply({format, _Enc, Fmt, Args}) -> {safe_io_format(Fmt, Args), ok};
io_text_and_reply({format, Fmt, Args}) -> {safe_io_format(Fmt, Args), ok};
io_text_and_reply({getopts}) -> {<<>>, [{encoding, unicode}, {binary, true}]};
io_text_and_reply(getopts) -> {<<>>, [{encoding, unicode}, {binary, true}]};
io_text_and_reply({setopts, _}) -> {<<>>, ok};
io_text_and_reply({setopts, _, _}) -> {<<>>, ok};
io_text_and_reply(Req) when is_tuple(Req), tuple_size(Req) >= 1 ->
    case element(1, Req) of
        get_line -> {<<>>, eof};
        get_chars -> {<<>>, eof};
        get_until -> {<<>>, eof};
        get_password -> {<<>>, eof};
        _ -> {<<>>, ok}
    end;
io_text_and_reply(_) -> {<<>>, ok}.

safe_io_format(Fmt, Args) ->
    try safe_chars(io_lib:format(Fmt, Args)) of
        B when is_binary(B) -> B
    catch
        _:_ -> <<>>
    end.

safe_apply_chars(Mod, Fun, ExtraArgs) ->
    try apply(Mod, Fun, ExtraArgs) of
        Chars -> safe_chars(Chars)
    catch
        _:_ -> <<>>
    end.

%% io_lib:format returns a list of UTF-8 byte integers for a binary Fmt, and a list of
%% codepoints for a charlist Fmt (OTP 29, verified).  Integers inside chardata lists are
%% codepoints for unicode:characters_to_binary, so distinguish via iolist_to_binary +
%% UTF-8 validity check (handles codepoints <= 255 like 233 correctly too).
safe_chars(Chars) when is_binary(Chars) ->
    case is_valid_utf8_bin(Chars) of
        true -> Chars;
        false -> unicode:characters_to_binary(Chars, latin1, utf8)
    end;
safe_chars(Chars) ->
    try iolist_to_binary(Chars) of
        Bin when is_binary(Bin) ->
            case is_valid_utf8_bin(Bin) of
                true -> Bin;
                false -> u2b_unicode(Chars)
            end
    catch
        _:_ -> u2b_unicode(Chars)
    end.

u2b_unicode(Chars) ->
    try unicode:characters_to_binary(Chars, unicode, utf8) of
        B when is_binary(B) -> B;
        _ -> <<>>
    catch
        _:_ -> <<>>
    end.

is_valid_utf8_bin(Bin) ->
    try unicode:characters_to_binary(Bin, utf8, utf8) of
        B2 when is_binary(B2) -> B2 =:= Bin;
        _ -> false
    catch
        _:_ -> false
    end.
