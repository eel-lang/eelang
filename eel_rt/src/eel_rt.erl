%% eel_rt — the runtime of the eel language (see spec.md §4.1).
%%
%% One module for the module build and the REPL. It holds the operations whose
%% semantics are Python's rather than Erlang's: truthiness, `+` over strings and
%% lists, ordering across types, `// % **`, iteration, indexing, `len`, `in` and
%% the Python-like value display of `print`.
%%
%% Cheap checks (a guard's truthiness) are inlined into the generated forms; the
%% functions here are the ones that need a call anyway.
-module(eel_rt).

-define(LINK_SERVER, '$eel_link_server').
-define(LINKS_TABLE, eel_links).

-export([
    truthy/1, add/2, merge/2, lt/2, le/2, gt/2, ge/2,
    mod/2, floordiv/2, pow/2,
    not_/1,
    iter/1, map/2, filter/2, reduce/2, reduce/3, range/3, zip/1, enumerate/2, join/2,
    at/2, slice/4, length/1, contains/2, count/2,
    method/3,
    spawn_eel/1, spawn_link_eel/1, spawn_monitor_eel/1,
    whereis_name/1, sleep/1, exit_current/1, app/1, apps/0,
    print/1, str/1, repr/1
]).

%% --- truthiness (Python's rule) ---

truthy(false) -> false;
truthy(nil) -> false;
truthy(0) -> false;
truthy(X) when is_float(X) -> X /= 0.0;
truthy(<<>>) -> false;
truthy([]) -> false;
truthy({}) -> false;
truthy(M) when is_map(M) -> map_size(M) > 0;
truthy(_) -> true.

%% --- operators ---

add(A, B) when is_number(A), is_number(B) -> A + B;
add(A, B) when is_binary(A), is_binary(B) -> <<A/binary, B/binary>>;
add(A, B) when is_list(A), is_list(B) -> A ++ B;
add(A, B) -> erlang:error({bad_argument, add, [A, B]}).

%% `a | b` — Python's dict union: a new map, `b` wins on equal keys. Sets do not
%% exist in eel, so any other pair of operands is an error.
merge(A, B) when is_map(A), is_map(B) -> maps:merge(A, B);
merge(A, B) -> erlang:error({bad_argument, merge, [A, B]}).

%% ordering, as in Python: numbers with numbers, strings with strings, lists and tuples
%% element by element (a missing element is smaller: [1] < [1, 2]); anything else crashes
lt(A, B) -> cmp_(A, B) =:= lt.
le(A, B) -> cmp_(A, B) =/= gt.
gt(A, B) -> cmp_(A, B) =:= gt.
ge(A, B) -> cmp_(A, B) =/= lt.

cmp_(A, B) when is_number(A), is_number(B) ->
    if A < B -> lt; A > B -> gt; true -> eq end;
cmp_(A, B) when is_binary(A), is_binary(B) ->
    if A < B -> lt; A > B -> gt; true -> eq end;
cmp_(A, B) when is_list(A), is_list(B) -> cmp_seq(A, B);
cmp_(A, B) when is_tuple(A), is_tuple(B) -> cmp_seq(tuple_to_list(A), tuple_to_list(B));
cmp_(A, B) -> erlang:error({bad_compare, A, B}).

cmp_seq([], []) -> eq;
cmp_seq([], _) -> lt;
cmp_seq(_, []) -> gt;
cmp_seq([X | Xs], [Y | Ys]) ->
    case cmp_(X, Y) of eq -> cmp_seq(Xs, Ys); Other -> Other end.

mod(A, B) when is_integer(A), is_integer(B) ->
    case B of
        0 -> erlang:error(badarith);
        _ -> R = A rem B, if R =:= 0 -> 0; (R < 0) =/= (B < 0) -> R + B; true -> R end
    end;
mod(A, B) when is_number(A), is_number(B) ->
    try math:fmod(A, B) of
        R when R == 0.0 -> 0.0;
        R when (R < 0) =/= (B < 0) -> R + B;
        R -> R
    catch
        _:_ -> erlang:error(badarith)
    end;
mod(A, B) -> erlang:error({bad_argument, mod, [A, B]}).

%% Python's `//` is floor division: Erlang's `div` truncates toward zero
floordiv(A, B) when is_integer(A), is_integer(B) ->
    case B of
        0 -> erlang:error(badarith);
        _ ->
            Quotient = A div B,
            Remainder = A rem B,
            case Remainder =/= 0 andalso ((Remainder < 0) =/= (B < 0)) of
                true -> Quotient - 1;
                false -> Quotient
            end
    end;
floordiv(A, B) when is_number(A), is_number(B) -> math:floor(A / B);
floordiv(A, B) -> erlang:error({bad_argument, floordiv, [A, B]}).

pow(A, B) when is_integer(A), is_integer(B), B >= 0 -> int_pow(A, B, 1);
pow(A, B) when is_number(A), is_number(B) -> math:pow(A, B);
pow(A, B) -> erlang:error({bad_argument, pow, [A, B]}).

int_pow(_A, 0, Acc) -> Acc;
int_pow(A, B, Acc) when B rem 2 =:= 1 -> int_pow(A * A, B div 2, Acc * A);
int_pow(A, B, Acc) -> int_pow(A * A, B div 2, Acc).

%% `and`/`or` are lowered into a `case` by the compiler (they must not evaluate both
%% sides); only `not` is a call, and it returns a boolean
not_(A) -> not truthy(A).

%% --- iteration and comprehensions ---

%% a dict iterates by keys, a list by elements, a string by its characters
iterable_list(M) when is_map(M) -> maps:keys(M);
iterable_list(L) when is_list(L) -> L;
iterable_list(T) when is_tuple(T) -> tuple_to_list(T);
iterable_list(B) when is_binary(B) -> [<<C/utf8>> || C <- unicode:characters_to_list(B)];
iterable_list(_) -> not_iterable.

iter(V) ->
    case iterable_list(V) of
        not_iterable -> erlang:error({bad_generator, V});
        L when is_list(L) -> L
    end.

map_items(Method, V) ->
    case iterable_list(V) of
        not_iterable -> erlang:error({bad_argument, Method, V});
        L when is_list(L) -> L
    end.

range(Start, Stop, Step) when is_integer(Start), is_integer(Stop), is_integer(Step) ->
    case Step of
        0 -> erlang:error({bad_argument, range, 0});
        _ -> range_(Start, Stop, Step, [])
    end;
range(Start, Stop, Step) ->
    Bad = case [V || V <- [Start, Stop, Step], not is_integer(V)] of
              [First | _] -> First;
              [] -> {Start, Stop, Step}
          end,
    erlang:error({bad_argument, range, Bad}).

range_(Start, Stop, Step, Acc) when Step > 0, Start < Stop -> range_(Start + Step, Stop, Step, [Start | Acc]);
range_(Start, Stop, Step, Acc) when Step < 0, Start > Stop -> range_(Start + Step, Stop, Step, [Start | Acc]);
range_(_Start, _Stop, _Step, Acc) -> lists:reverse(Acc).

zip([]) -> [];
zip(Colls) when is_list(Colls) ->
    Lists = [map_items(zip, C) || C <- Colls],
    zip_rows(Lists);
zip(Bad) ->
    erlang:error({bad_argument, zip, Bad}).

zip_rows(Lists) ->
    case lists:any(fun(L) -> L =:= [] end, Lists) of
        true -> [];
        false ->
            Heads = [hd(L) || L <- Lists],
            Tails = [tl(L) || L <- Lists],
            [list_to_tuple(Heads) | zip_rows(Tails)]
    end.

enumerate(Start, L) when is_integer(Start) -> enum_(map_items(enumerate, L), Start, []);
enumerate(Start, L) -> erlang:error({bad_argument, enumerate, [Start, L]}).

enum_([], _Index, Acc) -> lists:reverse(Acc);
enum_([X | Xs], Index, Acc) -> enum_(Xs, Index + 1, [{Index, X} | Acc]).

%% `map(F, XS)` and `reduce(F, XS[, Init])` are Python's functions over an
%% iterable.  An eel function cannot be lazy, so `map` returns a list — the
%% result of `list(map(F, XS))` in Python.  An iterable is a list, a tuple,
%% a string (its characters) or a dict (its keys), like `iter/1`, with tuples
%% added to match Python.  `reduce` calls `F(Acc, X)` left to right.
map(Fun, Coll) ->
    require_fun(map, Fun, 1),
    lists:map(Fun, map_items(map, Coll)).

%% `filter(F, XS)` is Python's `list(filter(F, XS))` over the same iterables as
%% `map`, with Python truthiness for both F's result and the `F = nil` form.
filter(Fun, Coll) ->
    Items = map_items(filter, Coll),
    case Fun of
        nil -> lists:filter(fun truthy/1, Items);
        _ ->
            require_fun(filter, Fun, 1),
            lists:filter(fun(X) -> truthy(Fun(X)) end, Items)
    end.

reduce(Fun, Coll) ->
    require_fun(reduce, Fun, 2),
    case map_items(reduce, Coll) of
        [] -> erlang:error({bad_argument, reduce, Coll});
        [First | Rest] -> reduce_(Fun, First, Rest)
    end.

reduce(Fun, Coll, Init) ->
    require_fun(reduce, Fun, 2),
    lists:foldl(fun(X, Acc) -> Fun(Acc, X) end, Init, map_items(reduce, Coll)).

reduce_(_Fun, Acc, []) -> Acc;
reduce_(Fun, Acc, [X | Xs]) -> reduce_(Fun, Fun(Acc, X), Xs).

join(Sep, Parts) when is_binary(Sep), is_list(Parts) ->
    case [P || P <- Parts, not is_binary(P)] of
        [] -> iolist_to_binary(lists:join(Sep, Parts));
        [Bad | _] -> erlang:error({bad_argument, join, Bad})
    end;
join(Sep, Parts) -> erlang:error({bad_argument, join, [Sep, Parts]}).

%% --- basic operations (Python semantics, dispatched on the value's type) ---

at(X, Index) when is_map(X) -> maps:get(Index, X);
at(X, Index) when is_binary(X), is_integer(Index) ->
    at_binary(X, Index);
at(X, Index) when is_integer(Index), is_list(X) -> at_seq(X, Index, list);
at(X, Index) when is_integer(Index), is_tuple(X) -> at_seq(tuple_to_list(X), Index, tuple);
at(X, Index) -> erlang:error({bad_argument, at, [X, Index]}).

at_seq(L, Index, Kind) ->
    Len = erlang:length(L),
    I = if Index < 0 -> Len + Index; true -> Index end,
    case I >= 0 andalso I < Len of
        true ->
            V = lists:nth(I + 1, L),
            case Kind of tuple -> V; list -> V end;
        false -> erlang:error({bad_index, Index})
    end.

at_binary(B, Index) ->
    Chars = unicode:characters_to_list(B),
    Len = erlang:length(Chars),
    I = if Index < 0 -> Len + Index; true -> Index end,
    case I >= 0 andalso I < Len of
        true -> unicode:characters_to_binary([lists:nth(I + 1, Chars)]);
        false -> erlang:error({bad_index, Index})
    end.

%% --- slicing ---

%% Python's slice semantics: omitted bounds are nil, negative indexes count from the
%% end, and the result has the receiver's type. Strings are sliced by characters.
slice(X, Start, Stop, Step) when is_list(X) ->
    slice_list(X, Start, Stop, Step);
slice(X, Start, Stop, Step) when is_tuple(X) ->
    list_to_tuple(slice_list(tuple_to_list(X), Start, Stop, Step));
slice(X, Start, Stop, Step) when is_binary(X) ->
    Chars = unicode:characters_to_list(X),
    unicode:characters_to_binary(slice_list(Chars, Start, Stop, Step));
slice(X, Start, Stop, Step) ->
    erlang:error({bad_argument, slice, [X, Start, Stop, Step]}).

slice_list(L, Start, Stop, Step) ->
    {S, E, St} = slice_indices(erlang:length(L), Start, Stop, Step),
    case St > 0 of
        true -> slice_forward(slice_skip(L, S), S, E, St, []);
        false ->
            Rev = lists:reverse(L),
            Len = erlang:length(L),
            RStart = Len - 1 - S,
            slice_forward(slice_skip(Rev, RStart), RStart, Len - 1 - E, -St, [])
    end.

slice_indices(Len, Start0, Stop0, Step0) ->
    Step = case Step0 of
               nil -> 1;
               N when is_integer(N) -> N;
               _ -> erlang:error({bad_argument, slice, Step0})
           end,
    case Step of
        0 -> erlang:error({bad_argument, slice, 0});
        _ -> ok
    end,
    {slice_start(Len, Start0, Step), slice_stop(Len, Stop0, Step), Step}.

slice_start(Len, nil, Step) when Step < 0 -> Len - 1;
slice_start(_Len, nil, _Step) -> 0;
slice_start(Len, I, Step) when is_integer(I) ->
    N = if I < 0 -> I + Len; true -> I end,
    if
        Step < 0, N < 0 -> -1;
        Step < 0, N >= Len -> Len - 1;
        Step < 0 -> N;
        N < 0 -> 0;
        N > Len -> Len;
        true -> N
    end;
slice_start(_Len, I, _Step) ->
    erlang:error({bad_argument, slice, I}).

slice_stop(_Len, nil, Step) when Step < 0 -> -1;
slice_stop(Len, nil, _Step) -> Len;
slice_stop(Len, I, Step) when is_integer(I) ->
    N = if I < 0 -> I + Len; true -> I end,
    if
        Step < 0, N < 0 -> -1;
        Step < 0, N >= Len -> Len - 1;
        Step < 0 -> N;
        N < 0 -> 0;
        N > Len -> Len;
        true -> N
    end;
slice_stop(_Len, I, _Step) ->
    erlang:error({bad_argument, slice, I}).

slice_forward(_L, Index, Stop, _Step, Acc) when Index >= Stop ->
    lists:reverse(Acc);
slice_forward([], _Index, _Stop, _Step, Acc) ->
    lists:reverse(Acc);
slice_forward([X | Rest], Index, Stop, Step, Acc) ->
    Next = Index + Step,
    case Next >= Stop of
        true -> lists:reverse([X | Acc]);
        false ->
            slice_forward(
                slice_skip(Rest, Step - 1), Next, Stop, Step, [X | Acc]
            )
    end.

slice_skip(L, 0) -> L;
slice_skip([_ | Rest], N) -> slice_skip(Rest, N - 1);
slice_skip([], _N) -> [].

length(X) when is_binary(X) -> erlang:length(unicode:characters_to_list(X));
length(X) when is_list(X) -> erlang:length(X);
length(X) when is_tuple(X) -> tuple_size(X);
length(X) when is_map(X) -> map_size(X);
length(X) -> erlang:error({bad_argument, length, X}).

contains(X, Y) when is_map(X) -> maps:is_key(Y, X);
contains(L, Y) when is_list(L) -> lists:member(Y, L);
contains(T, Y) when is_tuple(T) -> lists:member(Y, tuple_to_list(T));
contains(S, <<>>) when is_binary(S) -> true;
contains(S, Y) when is_binary(S), is_binary(Y) -> binary:match(S, Y) =/= nomatch;
contains(X, Y) -> erlang:error({bad_argument, contains, [X, Y]}).

count(X, Y) when is_list(X) -> count_list(X, Y, 0);
count(X, Y) when is_tuple(X) -> count_list(tuple_to_list(X), Y, 0);
count(X, Y) -> erlang:error({bad_argument, count, [X, Y]}).

count_list([], _Y, N) -> N;
count_list([E | Rest], Y, N) ->
    case E =:= Y of
        true -> count_list(Rest, Y, N + 1);
        false -> count_list(Rest, Y, N)
    end.

%% --- stdlib methods: the runtime dispatcher ---
%%
%% The compiler has the closed whitelist of (name, arity) pairs; the receiver's
%% type is still checked here, by matching.  A receiver of the wrong type gives
%% {bad_receiver, Method, Value}.  Methods of processes and applications are
%% effectful on purpose: they are the one exception to the non-mutating rule.
%%
%% All method calls go through this dispatcher, so the receiver is always
%% checked after the arguments are evaluated in exactly the same way.

method(count, Recv, [Value]) when is_list(Recv); is_tuple(Recv) ->
    count(Recv, Value);
method(join, Recv, [Arg]) when is_binary(Recv) -> join(Recv, Arg);

%% lists
method(sort, Recv, []) when is_list(Recv) ->
    sort_list(Recv, fun(X) -> X end, asc);
method(sort, Recv, [Key]) when is_list(Recv) ->
    require_fun(sort, Key, 1),
    sort_list(Recv, Key, asc);
method(sort_desc, Recv, []) when is_list(Recv) ->
    sort_list(Recv, fun(X) -> X end, desc);
method(sort_desc, Recv, [Key]) when is_list(Recv) ->
    require_fun(sort_desc, Key, 1),
    sort_list(Recv, Key, desc);
method(reverse, Recv, []) when is_list(Recv) -> lists:reverse(Recv);
method(index, Recv, [Value]) when is_list(Recv) -> index_found(Recv, Value);
method(flatten, Recv, []) when is_list(Recv) -> flatten_list(Recv);
method(unique, Recv, []) when is_list(Recv) -> unique_list(Recv);

%% tuples
method(index, Recv, [Value]) when is_tuple(Recv) ->
    index_found(tuple_to_list(Recv), Value);
method(reverse, Recv, []) when is_tuple(Recv) ->
    list_to_tuple(lists:reverse(tuple_to_list(Recv)));
method(sort, Recv, []) when is_tuple(Recv) ->
    list_to_tuple(sort_list(tuple_to_list(Recv), fun(X) -> X end, asc));
method(sort_desc, Recv, []) when is_tuple(Recv) ->
    list_to_tuple(sort_list(tuple_to_list(Recv), fun(X) -> X end, desc));

%% strings (indexes and lengths are in characters)
method(startswith, Recv, [Prefix]) when is_binary(Recv) ->
    str_startswith(Recv, Prefix);
method(endswith, Recv, [Suffix]) when is_binary(Recv) ->
    str_endswith(Recv, Suffix);
method(lower, Recv, []) when is_binary(Recv) -> string:lowercase(Recv);
method(upper, Recv, []) when is_binary(Recv) -> string:uppercase(Recv);
method(strip, Recv, []) when is_binary(Recv) ->
    str_strip(Recv, <<" \t\n\r\f\v">>, both);
method(lstrip, Recv, []) when is_binary(Recv) ->
    str_strip(Recv, <<" \t\n\r\f\v">>, leading);
method(rstrip, Recv, []) when is_binary(Recv) ->
    str_strip(Recv, <<" \t\n\r\f\v">>, trailing);
method(find, Recv, [Sub]) when is_binary(Recv) -> str_find(Recv, Sub);
method(rfind, Recv, [Sub]) when is_binary(Recv) -> str_rfind(Recv, Sub);
method(partition, Recv, [Sep]) when is_binary(Recv) ->
    str_partition(Recv, Sep, first);
method(rpartition, Recv, [Sep]) when is_binary(Recv) ->
    str_partition(Recv, Sep, last);
method(split, Recv, []) when is_binary(Recv) -> str_split_ws(Recv);
method(split, Recv, [Sep]) when is_binary(Recv) -> str_split(Recv, Sep, -1);
method(rsplit, Recv, []) when is_binary(Recv) -> str_split_ws(Recv);
method(rsplit, Recv, [Sep]) when is_binary(Recv) -> str_rsplit(Recv, Sep, -1);
method(rsplit, Recv, [Sep, Max]) when is_binary(Recv) ->
    str_rsplit(Recv, Sep, Max);
method(split, Recv, [Sep, Max]) when is_binary(Recv) -> str_split(Recv, Sep, Max);
method(replace, Recv, [Old, New]) when is_binary(Recv) ->
    str_replace(Recv, Old, New);
method(splitlines, Recv, []) when is_binary(Recv) -> str_splitlines(Recv);
method(strip, Recv, [Chars]) when is_binary(Recv) -> str_strip(Recv, Chars, both);
method(lstrip, Recv, [Chars]) when is_binary(Recv) ->
    str_strip(Recv, Chars, leading);
method(rstrip, Recv, [Chars]) when is_binary(Recv) ->
    str_strip(Recv, Chars, trailing);
method(to_atom, Recv, []) when is_binary(Recv) -> str_to_atom(Recv);

%% dict/map
method(keys, Recv, []) when is_map(Recv) -> maps:keys(Recv);
method(values, Recv, []) when is_map(Recv) -> maps:values(Recv);
method(items, Recv, []) when is_map(Recv) -> maps:to_list(Recv);
method(get, Recv, [Key]) when is_map(Recv) -> maps:get(Key, Recv, nil);
method(get, Recv, [Key, Default]) when is_map(Recv) ->
    maps:get(Key, Recv, Default);

%% process information
method(is_alive, Pid, []) when is_pid(Pid) -> erlang:is_process_alive(Pid);
method(get_info, Pid, []) when is_pid(Pid) -> process_info_map(Pid);
method(get_status, Pid, []) when is_pid(Pid) -> process_item(Pid, status);
method(get_name, Pid, []) when is_pid(Pid) ->
    case erlang:process_info(Pid, registered_name) of
        {registered_name, Name} -> Name;
        _ -> nil
    end;
method(get_dict, Pid, []) when is_pid(Pid) ->
    case erlang:process_info(Pid, dictionary) of
        undefined -> nil;
        {dictionary, Dict} -> maps:from_list(clean_dict(Dict))
    end;
method(get_parent, Pid, []) when is_pid(Pid) ->
    case erlang:process_info(Pid, dictionary) of
        undefined -> nil;
        {dictionary, Dict} ->
            case lists:keyfind('$eel_parent', 1, Dict) of
                {_, Parent} -> Parent;
                false -> nil
            end
    end;
method(get_links, Pid, []) when is_pid(Pid) ->
    case erlang:process_info(Pid, links) of
        undefined -> nil;
        {links, RawLinks} -> merge_links(RawLinks, virtual_neighbors(Pid))
    end;

%% links, monitors, signals
method(link, Pid, [Other]) when is_pid(Pid) ->
    require_self(link, Pid),
    link_virtual(Pid, Other);
method(unlink, Pid, [Other]) when is_pid(Pid) ->
    require_self(unlink, Pid),
    require_pid(unlink, Other),
    unlink_virtual(Pid, Other),
    erlang:unlink(Other),
    true;
method(monitor, Pid, [Target]) when is_pid(Pid) ->
    require_self(monitor, Pid),
    require_pid(monitor, Target),
    erlang:monitor(process, Target, [{tag, down}]);
method(demonitor, Pid, [Ref]) when is_pid(Pid) ->
    require_self(demonitor, Pid),
    require_ref(demonitor, Ref),
    erlang:demonitor(Ref),
    true;
method(demonitor, Pid, [Ref, Flush]) when is_pid(Pid) ->
    require_self(demonitor, Pid),
    require_ref(demonitor, Ref),
    case truthy(Flush) of
        true -> erlang:demonitor(Ref, [flush]);
        false -> erlang:demonitor(Ref)
    end,
    true;
method(get_monitors, Pid, []) when is_pid(Pid) ->
    case process_item(Pid, monitors) of
        nil -> nil;
        Monitors -> [element(2, Monitor) || Monitor <- Monitors]
    end;
method(get_monitored_by, Pid, []) when is_pid(Pid) ->
    case process_item(Pid, monitored_by) of
        nil -> nil;
        Pids -> filter_link_server(Pids)
    end;
method(send, Pid, [Msg]) when is_pid(Pid) -> erlang:send(Pid, Msg);
method(send_after, Pid, [Time, Msg]) when is_pid(Pid) ->
    require_nonneg_integer(send_after, Time),
    erlang:send_after(Time, Pid, Msg);
method(exit, Pid, [Reason]) when is_pid(Pid) ->
    deliver_exit(Pid, self(), Reason),
    true;
method(kill, Pid, []) when is_pid(Pid) ->
    erlang:exit(Pid, kill),
    true;
method(trap_exit, Pid, [Flag]) when is_pid(Pid) ->
    require_self(trap_exit, Pid),
    process_flag(trap_exit, truthy(Flag)),
    true;
method(is_trapping_exit, Pid, []) when is_pid(Pid) ->
    case erlang:process_info(Pid, trap_exit) of
        {trap_exit, Flag} -> Flag;
        undefined -> false
    end;
method(register, Pid, [Name]) when is_pid(Pid) ->
    require_atom(register, Name),
    try erlang:register(Name, Pid) of
        true -> true
    catch
        error:badarg -> erlang:error({bad_argument, register, Name})
    end;

%% applications: an application is a {eel_app, Name} handle made by app(Name)
method(get_env, {eel_app, App}, []) ->
    maps:from_list(application:get_all_env(App));
method(get_env, {eel_app, App}, [Key]) -> app_get_env(App, Key);
method(get_env, {eel_app, App}, [Key, Default]) ->
    app_get_env_default(App, Key, Default);
method(set_env, {eel_app, App}, [Key, Value]) ->
    require_atom(set_env, Key),
    app_result(set_env, App, application:set_env(App, Key, Value));
method(unset_env, {eel_app, App}, [Key]) ->
    require_atom(unset_env, Key),
    app_result(unset_env, App, application:unset_env(App, Key));
method(is_loaded, {eel_app, App}, []) ->
    lists:keymember(App, 1, application:loaded_applications());
method(is_running, {eel_app, App}, []) ->
    lists:keymember(App, 1, application:which_applications());
method(start, {eel_app, App}, []) -> app_start(App);
method(ensure_started, {eel_app, App}, []) -> app_ensure_started(App);
method(stop, {eel_app, App}, []) -> app_stop(App);
method(load, {eel_app, App}, []) -> app_load(App);
method(unload, {eel_app, App}, []) -> app_unload(App);
method(get_key, {eel_app, App}, [Key]) -> app_get_key(App, Key);
method(get_keys, {eel_app, App}, []) -> app_get_keys(App);
method(get_version, {eel_app, App}, []) -> app_get_key(App, vsn);
method(get_description, {eel_app, App}, []) -> app_get_key(App, description);
method(get_modules, {eel_app, App}, []) -> app_get_key(App, modules);
method(get_deps, {eel_app, App}, []) -> app_get_key(App, applications);
method(get_dir, {eel_app, App}, []) -> app_get_dir(App);
method(get_master, {eel_app, App}, []) -> app_get_master(App);
method(get_processes, {eel_app, App}, []) -> app_get_processes(App);
method(Name, Recv, _Args) -> erlang:error({bad_receiver, Name, Recv}).

%% --- list and tuple helpers ---

index_found(List, Value) ->
    case index_of(List, Value, 0) of
        -1 -> erlang:error({not_found, Value});
        Index -> Index
    end.

index_of([], _Value, _Index) -> -1;
index_of([Value | _], Value, Index) -> Index;
index_of([_ | Rest], Value, Index) -> index_of(Rest, Value, Index + 1).

flatten_list(List) -> lists:reverse(flatten_rev(List, [])).

flatten_rev([], Acc) -> Acc;
flatten_rev([Item | Rest], Acc) when is_list(Item) ->
    flatten_rev(Rest, flatten_rev(Item, Acc));
flatten_rev([Item | Rest], Acc) -> flatten_rev(Rest, [Item | Acc]).

unique_list(List) -> lists:reverse(unique_rev(List, #{}, [])).

unique_rev([], _Seen, Acc) -> Acc;
unique_rev([Item | Rest], Seen, Acc) ->
    case maps:is_key(Item, Seen) of
        true -> unique_rev(Rest, Seen, Acc);
        false -> unique_rev(Rest, Seen#{Item => true}, [Item | Acc])
    end.

%% Sort with the language's own < (eel_rt:lt/2), evaluating Key once per element
%% and using the original index to break ties, so the sort is stable for both
%% directions.
sort_list(List, Key, Dir) ->
    Keyed = keyed_list(List, Key, 0),
    Sorted = lists:sort(fun(A, B) -> sort_before(A, B, Dir) end, Keyed),
    [Element || {_Key, _Index, Element} <- Sorted].

keyed_list([], _Key, _Index) -> [];
keyed_list([Element | Rest], Key, Index) ->
    [{Key(Element), Index, Element} | keyed_list(Rest, Key, Index + 1)].

sort_before({KeyA, IndexA, _}, {KeyB, IndexB, _}, asc) ->
    case lt(KeyA, KeyB) of
        true -> true;
        false ->
            case lt(KeyB, KeyA) of
                true -> false;
                false -> IndexA < IndexB
            end
    end;
sort_before({KeyA, IndexA, _}, {KeyB, IndexB, _}, desc) ->
    case lt(KeyB, KeyA) of
        true -> true;
        false ->
            case lt(KeyA, KeyB) of
                true -> false;
                false -> IndexA < IndexB
            end
    end.

%% --- string helpers (all positions and lengths are in characters) ---

str_find(Recv, Sub) when is_binary(Sub) ->
    find_index(unicode:characters_to_list(Recv), unicode:characters_to_list(Sub));
str_find(_Recv, Sub) -> erlang:error({bad_argument, find, Sub}).

str_rfind(Recv, Sub) when is_binary(Sub) ->
    rfind_index(unicode:characters_to_list(Recv), unicode:characters_to_list(Sub));
str_rfind(_Recv, Sub) -> erlang:error({bad_argument, rfind, Sub}).

str_startswith(Recv, Prefix) when is_binary(Prefix) ->
    string:prefix(Recv, Prefix) =/= nomatch;
str_startswith(_Recv, Prefix) ->
    erlang:error({bad_argument, startswith, Prefix}).

str_endswith(Recv, Suffix) when is_binary(Suffix) ->
    LenR = byte_size(Recv),
    LenS = byte_size(Suffix),
    LenR >= LenS andalso binary:part(Recv, LenR - LenS, LenS) =:= Suffix;
str_endswith(_Recv, Suffix) ->
    erlang:error({bad_argument, endswith, Suffix}).

str_replace(Recv, Old, New) when is_binary(Old), is_binary(New) ->
    case Old of
        <<>> ->
            Chars = unicode:characters_to_list(Recv),
            NewChars = unicode:characters_to_list(New),
            unicode:characters_to_binary(
                [NewChars | [[Char, NewChars] || Char <- Chars]]
            );
        _ ->
            binary:replace(Recv, Old, New, [global])
    end;
str_replace(_Recv, Old, New) ->
    erlang:error({bad_argument, replace, [Old, New]}).

str_splitlines(<<>>) -> [];
str_splitlines(Recv) when is_binary(Recv) ->
    Chars = unicode:characters_to_list(Recv),
    Parts = scan_splitlines(Chars, [], []),
    [unicode:characters_to_binary(P) || P <- Parts].

scan_splitlines([], [], LinesRev) -> lists:reverse(LinesRev);
scan_splitlines([], CurRev, LinesRev) ->
    lists:reverse([lists:reverse(CurRev) | LinesRev]);
scan_splitlines([13, 10 | Rest], CurRev, LinesRev) ->
    scan_splitlines(Rest, [], [lists:reverse(CurRev) | LinesRev]);
scan_splitlines([13 | Rest], CurRev, LinesRev) ->
    scan_splitlines(Rest, [], [lists:reverse(CurRev) | LinesRev]);
scan_splitlines([C | Rest], CurRev, LinesRev) ->
    case is_line_break_cp(C) of
        true -> scan_splitlines(Rest, [], [lists:reverse(CurRev) | LinesRev]);
        false -> scan_splitlines(Rest, [C | CurRev], LinesRev)
    end.

is_line_break_cp(C) when C =:= 10; C =:= 11; C =:= 12; C =:= 16#1C; C =:= 16#1D;
                         C =:= 16#1E; C =:= 16#85; C =:= 16#2028; C =:= 16#2029 -> true;
is_line_break_cp(_) -> false.

str_split_ws(Recv) ->
    string:lexemes(Recv, " \t\n\r\f\v").

str_to_atom(Recv) ->
    try binary_to_existing_atom(Recv, utf8)
    catch
        error:badarg -> erlang:error({bad_argument, to_atom, Recv})
    end.

find_index(Hay, Needle) -> find_index(Hay, Needle, 0).

find_index(Hay, Needle, Pos) ->
    case has_prefix(Needle, Hay) of
        true -> Pos;
        false ->
            case Hay of
                [] -> -1;
                [_ | Rest] -> find_index(Rest, Needle, Pos + 1)
            end
    end.

rfind_index(Hay, Needle) -> rfind_index(Hay, Needle, 0, -1).

rfind_index(Hay, Needle, Pos, Last) ->
    case has_prefix(Needle, Hay) of
        true ->
            case Hay of
                [] -> Pos;
                [_ | Rest] -> rfind_index(Rest, Needle, Pos + 1, Pos)
            end;
        false ->
            case Hay of
                [] -> Last;
                [_ | Rest] -> rfind_index(Rest, Needle, Pos + 1, Last)
            end
    end.

has_prefix([], _) -> true;
has_prefix([Char | Prefix], [Char | Rest]) -> has_prefix(Prefix, Rest);
has_prefix(_, _) -> false.

str_partition(Recv, Sep, Which) when is_binary(Sep), Sep =/= <<>> ->
    Hay = unicode:characters_to_list(Recv),
    Needle = unicode:characters_to_list(Sep),
    Index = case Which of
        first -> find_index(Hay, Needle);
        last -> rfind_index(Hay, Needle)
    end,
    case Index of
        -1 when Which =:= first -> {Recv, <<>>, <<>>};
        -1 -> {<<>>, <<>>, Recv};
        _ ->
            Before = unicode:characters_to_binary(lists:sublist(Hay, Index)),
            After = unicode:characters_to_binary(
                lists:nthtail(Index + erlang:length(Needle), Hay)
            ),
            {Before, Sep, After}
    end;
str_partition(_Recv, Sep, Which) ->
    Method = case Which of first -> partition; last -> rpartition end,
    erlang:error({bad_argument, Method, Sep}).

str_split(Recv, Sep, Max) when is_binary(Sep), Sep =/= <<>>, is_integer(Max) ->
    Chars = unicode:characters_to_list(Recv),
    Needle = unicode:characters_to_list(Sep),
    Parts = split_chars(Chars, Needle, Max, []),
    [unicode:characters_to_binary(Part) || Part <- Parts];
str_split(_Recv, Sep, Max) -> erlang:error({bad_argument, split, [Sep, Max]}).

split_chars(Chars, _Needle, 0, Acc) -> lists:reverse([Chars | Acc]);
split_chars(Chars, Needle, Max, Acc) ->
    case split_first(Chars, Needle) of
        nomatch -> lists:reverse([Chars | Acc]);
        {Before, After} ->
            split_chars(After, Needle, Max - 1, [Before | Acc])
    end.

split_first(Chars, Needle) ->
    case find_index(Chars, Needle) of
        -1 -> nomatch;
        Index ->
            {lists:sublist(Chars, Index),
             lists:nthtail(Index + erlang:length(Needle), Chars)}
    end.

str_rsplit(Recv, Sep, Max)
        when is_binary(Sep), Sep =/= <<>>, is_integer(Max) ->
    Chars = unicode:characters_to_list(Recv),
    Needle = unicode:characters_to_list(Sep),
    Parts = rsplit_chars(Chars, Needle, Max, []),
    [unicode:characters_to_binary(Part) || Part <- Parts];
str_rsplit(_Recv, Sep, Max) ->
    erlang:error({bad_argument, rsplit, [Sep, Max]}).

rsplit_chars(Chars, _Needle, 0, Acc) -> [Chars | Acc];
rsplit_chars(Chars, Needle, Max, Acc) ->
    case rfind_index(Chars, Needle) of
        -1 -> [Chars | Acc];
        Index ->
            Before = lists:sublist(Chars, Index),
            After = lists:nthtail(Index + erlang:length(Needle), Chars),
            rsplit_chars(Before, Needle, Max - 1, [After | Acc])
    end.

str_strip(Recv, Chars, Dir) when is_binary(Chars) ->
    Hay = unicode:characters_to_list(Recv),
    Set = unicode:characters_to_list(Chars),
    Trimmed = case Dir of
        leading -> drop_left(Hay, Set);
        trailing -> lists:reverse(drop_left(lists:reverse(Hay), Set));
        both ->
            lists:reverse(drop_left(lists:reverse(drop_left(Hay, Set)), Set))
    end,
    unicode:characters_to_binary(Trimmed);
str_strip(_Recv, Chars, _Dir) -> erlang:error({bad_argument, strip, Chars}).

drop_left([Char | Rest] = List, Set) ->
    case lists:member(Char, Set) of
        true -> drop_left(Rest, Set);
        false -> List
    end;
drop_left([], _Set) -> [].

%% --- process helpers ---

require_self(Method, Pid) ->
    case Pid =:= self() of
        true -> ok;
        false -> erlang:error({bad_receiver, Method, Pid})
    end.

require_atom(_Method, Value) when is_atom(Value) -> ok;
require_atom(Method, Value) -> erlang:error({bad_argument, Method, Value}).

require_pid(_Method, Value) when is_pid(Value) -> ok;
require_pid(Method, Value) -> erlang:error({bad_argument, Method, Value}).

require_ref(_Method, Value) when is_reference(Value) -> ok;
require_ref(Method, Value) -> erlang:error({bad_argument, Method, Value}).

require_nonneg_integer(_Method, Value)
        when is_integer(Value), Value >= 0 -> ok;
require_nonneg_integer(Method, Value) ->
    erlang:error({bad_argument, Method, Value}).

require_fun(_Method, Value, Arity) when is_function(Value, Arity) -> ok;
require_fun(Method, Value, _Arity) ->
    erlang:error({bad_argument, Method, Value}).

process_item(Pid, Item) ->
    case erlang:process_info(Pid, Item) of
        undefined -> nil;
        [] -> [];
        {Item, Value} -> Value
    end.

process_info_map(Pid) ->
    Items = [registered_name, current_function, initial_call, status,
             message_queue_len, messages, links, dictionary, trap_exit,
             error_handler, priority, group_leader, total_heap_size, heap_size,
             stack_size, reductions, memory, garbage_collection, suspending,
             monitors, monitored_by, message_queue_data],
    case erlang:process_info(Pid, Items) of
        undefined -> nil;
        Info -> clean_process_info(Pid, maps:from_list(Info))
    end.

clean_process_info(Pid, Info) ->
    Info1 = case maps:find(dictionary, Info) of
        {ok, Dict} -> Info#{dictionary => clean_dict(Dict)};
        error -> Info
    end,
    Info2 = case maps:find(links, Info1) of
        {ok, RawLinks} ->
            Info1#{links => merge_links(RawLinks, virtual_neighbors(Pid))};
        error -> Info1
    end,
    Info3 = case maps:find(monitored_by, Info2) of
        {ok, MonitoredBy} ->
            Info2#{monitored_by => filter_link_server(MonitoredBy)};
        error -> Info2
    end,
    case maps:get(registered_name, Info3, []) of
        [] -> Info3#{registered_name => nil};
        _ -> Info3
    end.

clean_dict(Dict) ->
    [Entry || {Key, _} = Entry <- Dict, Key =/= '$eel_parent'].

%% eel's spawn keeps the parent pid in the child's process dictionary; the
%% internal key is hidden from get_dict/get_info.
spawn_eel(Fun) when is_function(Fun, 0) ->
    Parent = self(),
    erlang:spawn(fun() -> put('$eel_parent', Parent), Fun() end);
spawn_eel(Fun) -> erlang:error({bad_argument, spawn, Fun}).

%% The child waits for the go message until its link or monitor is in place,
%% so a child that dies immediately cannot slip past it.
spawn_waiting(Parent, Fun) ->
    erlang:spawn(fun() ->
        receive
            {'$eel_go', Parent} ->
                put('$eel_parent', Parent),
                Fun()
        end
    end).

spawn_link_eel(Fun) when is_function(Fun, 0) ->
    Parent = self(),
    Child = spawn_waiting(Parent, Fun),
    try
        link_virtual(Parent, Child),
        Child ! {'$eel_go', Parent},
        Child
    catch
        Class:Reason:Stack ->
            erlang:exit(Child, kill),
            erlang:raise(Class, Reason, Stack)
    end;
spawn_link_eel(Fun) -> erlang:error({bad_argument, spawn_link, Fun}).

spawn_monitor_eel(Fun) when is_function(Fun, 0) ->
    Parent = self(),
    Child = spawn_waiting(Parent, Fun),
    Ref = erlang:monitor(process, Child, [{tag, down}]),
    Child ! {'$eel_go', Parent},
    {Child, Ref};
spawn_monitor_eel(Fun) -> erlang:error({bad_argument, spawn_monitor, Fun}).

%% --- virtual links ---
%%
%% Erlang tags link exit messages with the atom 'EXIT', which eel cannot spell
%% (capitals are snake_cased: Exit -> exit), and monitor/3 lets us choose the
%% monitor tag but not the link tag.  eel links therefore go through a small
%% server: it keeps the symmetric edge set, monitors the linked processes and
%% delivers the eel-shaped (exit, From, Reason) message, or an ordinary exit
%% signal to a process that does not trap exits.  The graph is exposed by
%% get_links/get_info; real links established by Erlang code are still shown
%% (and keep their ordinary Erlang behaviour).

virtual_neighbors(Pid) ->
    case ets:whereis(?LINKS_TABLE) of
        undefined -> [];
        _ -> [Neighbor || {_, Neighbor} <- ets:lookup(?LINKS_TABLE, Pid)]
    end.

merge_links(RawLinks, VirtualLinks) ->
    RawLinks ++ [N || N <- VirtualLinks, not lists:member(N, RawLinks)].

filter_link_server(Pids) ->
    case erlang:whereis(?LINK_SERVER) of
        undefined -> Pids;
        Server -> [P || P <- Pids, P =/= Server]
    end.

link_virtual(Pid, Other) when is_pid(Other) ->
    case link_server_call({link, Pid, Other}) of
        ok -> true;
        dead -> deliver_exit(Pid, Other, noproc), true;
        bad_request -> erlang:error({bad_argument, link, Other})
    end;
link_virtual(_Pid, Other) -> erlang:error({bad_argument, link, Other}).

unlink_virtual(Pid, Other) ->
    case link_server_call({unlink, Pid, Other}) of
        ok -> ok;
        bad_request -> erlang:error({bad_argument, unlink, Other})
    end.

link_server_call(Request) ->
    Server = ensure_link_server(),
    MonitorRef = erlang:monitor(process, Server),
    Ref = make_ref(),
    Server ! {link_call, self(), Ref, Request},
    receive
        {link_reply, Ref, Reply} ->
            erlang:demonitor(MonitorRef, [flush]),
            Reply;
        {'DOWN', MonitorRef, process, Server, Reason} ->
            erlang:error({link_server_down, Reason})
    after 5000 ->
        erlang:demonitor(MonitorRef, [flush]),
        erlang:error({link_server_timeout, Request})
    end.

ensure_link_server() -> ensure_link_server(5).

ensure_link_server(0) ->
    erlang:error(link_server_start_failed);
ensure_link_server(Attempts) ->
    case erlang:whereis(?LINK_SERVER) of
        undefined ->
            case start_link_server() of
                {ok, Candidate} -> Candidate;
                retry -> ensure_link_server(Attempts - 1)
            end;
        Pid -> Pid
    end.

start_link_server() ->
    Starter = self(),
    Candidate = erlang:spawn(fun() ->
        try erlang:register(?LINK_SERVER, self()) of
            true ->
                ets:new(?LINKS_TABLE, [named_table, protected, bag]),
                Starter ! {?LINK_SERVER, self(), started},
                link_server_loop(#{})
        catch
            error:badarg ->
                Starter ! {?LINK_SERVER, self(), lost}
        end
    end),
    receive
        {?LINK_SERVER, Candidate, started} -> {ok, Candidate};
        {?LINK_SERVER, Candidate, lost} -> retry
    after 5000 ->
        exit(Candidate, kill),
        erlang:error(link_server_start_failed)
    end.

link_server_loop(Monitors) ->
    receive
        {link_call, From, Ref, {link, A, B}}
                when is_pid(From), From =:= A, is_pid(B) ->
            {Reply, Monitors1} = link_server_link(A, B, Monitors),
            From ! {link_reply, Ref, Reply},
            link_server_loop(Monitors1);
        {link_call, From, Ref, {unlink, A, B}}
                when is_pid(From), From =:= A, is_pid(B) ->
            ets:delete_object(?LINKS_TABLE, {A, B}),
            ets:delete_object(?LINKS_TABLE, {B, A}),
            Monitors1 = maybe_drop_monitor(B, maybe_drop_monitor(A, Monitors)),
            From ! {link_reply, Ref, ok},
            link_server_loop(Monitors1);
        {link_call, From, Ref, _Request} ->
            case is_pid(From) of
                true -> From ! {link_reply, Ref, bad_request};
                false -> ok
            end,
            link_server_loop(Monitors);
        {'DOWN', MonitorRef, process, Pid, Reason} ->
            link_server_loop(
                link_server_down(Pid, MonitorRef, Reason, Monitors)
            );
        _Other ->
            link_server_loop(Monitors)
    end.

link_server_link(A, A, Monitors) -> {ok, Monitors};
link_server_link(A, B, Monitors) ->
    case erlang:is_process_alive(B) of
        false -> {dead, Monitors};
        true ->
            ensure_edge(A, B),
            Monitors1 = ensure_link_monitor(A, ensure_link_monitor(B, Monitors)),
            {ok, Monitors1}
    end.

ensure_edge(A, B) ->
    case ets:member(?LINKS_TABLE, {A, B}) of
        true -> ok;
        false -> ets:insert(?LINKS_TABLE, {A, B})
    end,
    case ets:member(?LINKS_TABLE, {B, A}) of
        true -> ok;
        false -> ets:insert(?LINKS_TABLE, {B, A})
    end.

ensure_link_monitor(Pid, Monitors) ->
    case maps:is_key(Pid, Monitors) of
        true -> Monitors;
        false -> Monitors#{Pid => erlang:monitor(process, Pid)}
    end.

maybe_drop_monitor(Pid, Monitors) ->
    case ets:lookup(?LINKS_TABLE, Pid) of
        [] ->
            case maps:find(Pid, Monitors) of
                {ok, MonitorRef} ->
                    erlang:demonitor(MonitorRef, [flush]),
                    maps:remove(Pid, Monitors);
                error -> Monitors
            end;
        _ -> Monitors
    end.

link_server_down(Pid, MonitorRef, Reason, Monitors) ->
    case maps:get(Pid, Monitors, undefined) of
        MonitorRef ->
            Monitors1 = maps:remove(Pid, Monitors),
            Neighbors = virtual_neighbors(Pid),
            lists:foreach(fun(Neighbor) ->
                ets:delete_object(?LINKS_TABLE, {Pid, Neighbor}),
                ets:delete_object(?LINKS_TABLE, {Neighbor, Pid})
            end, Neighbors),
            lists:foldl(fun(Neighbor, AccMonitors) ->
                deliver_exit(Neighbor, Pid, Reason),
                maybe_drop_monitor(Neighbor, AccMonitors)
            end, Monitors1, Neighbors);
        _ -> Monitors
    end.

deliver_exit(Pid, _From, kill) -> erlang:exit(Pid, kill);
deliver_exit(Pid, From, Reason) ->
    %% An exit signal has no custom tag, so trapping processes get an ordinary
    %% {'exit', ...} message.  The check and the delivery cannot be atomic: a
    %% concurrent trap_exit change is a documented race of this workaround.
    case erlang:process_info(Pid, trap_exit) of
        {trap_exit, true} -> erlang:send(Pid, {'exit', From, Reason});
        {trap_exit, false} -> erlang:exit(Pid, Reason);
        undefined -> ok
    end.

%% --- builtins near processes ---

whereis_name(Name) when is_atom(Name) ->
    case erlang:whereis(Name) of
        undefined -> nil;
        Pid -> Pid
    end;
whereis_name(Name) -> erlang:error({bad_argument, whereis, Name}).

sleep(Ms) when is_integer(Ms), Ms >= 0 ->
    timer:sleep(Ms),
    nil;
sleep(Ms) -> erlang:error({bad_argument, sleep, Ms}).

exit_current(Reason) -> erlang:exit(Reason).

%% --- application helpers ---

app(Name) when is_atom(Name) -> {eel_app, Name};
app(Name) -> erlang:error({bad_argument, app, Name}).

apps() ->
    [{Name, to_binary(Description), to_binary(Version)}
     || {Name, Description, Version} <- application:which_applications()].

to_binary(Bin) when is_binary(Bin) -> Bin;
to_binary(Chars) -> unicode:characters_to_binary(Chars).

app_get_env(App, Key) ->
    require_atom(get_env, Key),
    case application:get_env(App, Key) of
        {ok, Value} -> Value;
        undefined -> nil
    end.

app_get_env_default(App, Key, Default) ->
    require_atom(get_env, Key),
    case application:get_env(App, Key) of
        {ok, Value} -> Value;
        undefined -> Default
    end.

app_result(_Operation, _App, ok) -> true;
app_result(Operation, App, {error, Reason}) ->
    erlang:error({application_error, Operation, App, Reason}).

app_start(App) ->
    case application:start(App) of
        ok -> true;
        {error, {already_started, App}} -> true;
        {error, Reason} -> erlang:error({application_error, start, App, Reason})
    end.

app_ensure_started(App) ->
    case application:ensure_all_started(App) of
        {ok, _Started} -> true;
        {error, Reason} ->
            erlang:error({application_error, ensure_started, App, Reason})
    end.

app_stop(App) ->
    case application:stop(App) of
        ok -> true;
        {error, {not_started, App}} -> true;
        {error, Reason} -> erlang:error({application_error, stop, App, Reason})
    end.

app_load(App) ->
    case application:load(App) of
        ok -> true;
        {error, {already_loaded, App}} -> true;
        {error, Reason} -> erlang:error({application_error, load, App, Reason})
    end.

app_unload(App) ->
    case application:unload(App) of
        ok -> true;
        {error, {not_loaded, App}} -> true;
        {error, Reason} -> erlang:error({application_error, unload, App, Reason})
    end.

app_get_key(App, Key) ->
    require_atom(get_key, Key),
    case application:get_key(App, Key) of
        {ok, Value} -> app_value(Key, Value);
        undefined -> nil
    end.

app_get_keys(App) ->
    case application:get_all_key(App) of
        {ok, Pairs} ->
            maps:from_list([{Key, app_value(Key, Value)} || {Key, Value} <- Pairs]);
        undefined -> nil
    end.

%% The .app file carries its textual fields as Erlang charlists; eel strings are
%% binaries, so those two fields are converted.  Everything else is kept raw.
app_value(Key, Value) when (Key =:= vsn orelse Key =:= description),
                           is_list(Value) ->
    unicode:characters_to_binary(Value);
app_value(_Key, Value) -> Value.

app_get_dir(App) ->
    case code:lib_dir(App) of
        {error, _} ->
            %% A flat eel build keeps <app>.app directly in ebin, which
            %% code:lib_dir/1 does not recognise as a lib directory.
            case code:where_is_file(atom_to_list(App) ++ ".app") of
                non_existing -> nil;
                Path -> to_binary(filename:dirname(Path))
            end;
        Path -> to_binary(Path)
    end.

app_get_master(App) ->
    case lists:keyfind(App, 1, running_apps()) of
        {App, Pid} when is_pid(Pid) -> Pid;
        _ -> nil
    end.

app_get_processes(App) ->
    case app_get_master(App) of
        nil -> [];
        Master ->
            [Master | lists:flatmap(fun tree_processes/1, app_roots(Master))]
    end.

running_apps() ->
    proplists:get_value(running, application:info(), []).

app_roots(Master) ->
    try application_master:get_child(Master) of
        {Root, _App} when is_pid(Root) -> [Root];
        _ -> []
    catch
        _:_ -> []
    end.

tree_processes(Pid) ->
    case supervisor_children(Pid) of
        not_supervisor -> [Pid];
        Children -> [Pid | lists:flatmap(fun child_processes/1, Children)]
    end.

child_processes({_Id, Child, supervisor, _Modules}) when is_pid(Child) ->
    tree_processes(Child);
child_processes({_Id, Child, _Type, _Modules}) when is_pid(Child) -> [Child];
child_processes(_) -> [].

supervisor_children(Pid) ->
    case looks_like_supervisor(Pid) of
        false -> not_supervisor;
        true ->
            try gen_server:call(Pid, which_children, 1000) of
                Children when is_list(Children) -> Children;
                _ -> not_supervisor
            catch
                _:_ -> not_supervisor
            end
    end.

looks_like_supervisor(Pid) ->
    case erlang:process_info(Pid, dictionary) of
        {dictionary, Dict} ->
            case lists:keyfind('$initial_call', 1, Dict) of
                {_, {supervisor, _, _}} -> true;
                _ -> false
            end;
        _ -> false
    end.

%% --- print and the Python-like value display ---

print(X) ->
    io:put_chars([str(X), $\n]),
    nil.

%% As in Python: a string is shown as it is, every other value exactly as
%% `repr/1` renders it, so `print(x)`, `f"{x}"`, the cell result and `repr(x)`
%% never show one value two ways.
str(X) when is_binary(X) -> X;
str(X) -> repr(X).

join_items(Items) -> lists:join(<<", ">>, Items).

%% --- Python-style repr: the one rendering of a value ---

%% `repr/1` always returns one flat UTF-8 binary, a value of its own
%% (`repr(xs) == "[1, 'a']"`), and `str/1` is built on it.
repr(X) ->
    try
        unicode:characters_to_binary(repr_iodata(X))
    catch
        _:_ -> unicode:characters_to_binary(io_lib:format("~p", [X]))
    end.

repr_iodata(X) when is_binary(X) -> repr_string(X);
repr_iodata(true) -> <<"True">>;
repr_iodata(false) -> <<"False">>;
repr_iodata(nil) -> <<"None">>;
repr_iodata(X) when is_atom(X) -> repr_atom(X);
repr_iodata(X) when is_integer(X) -> integer_to_binary(X);
repr_iodata(X) when is_float(X) -> repr_float(X);
repr_iodata(X) when is_list(X) ->
    [<<"[">>, join_items([repr_iodata(I) || I <- X]), <<"]">>];
repr_iodata(X) when is_tuple(X) -> repr_tuple(X);
repr_iodata(X) when is_map(X) -> repr_map(X);
repr_iodata(X) -> io_lib:format("~p", [X]).

repr_tuple(T) when tuple_size(T) =:= 0 -> <<"()">>;
repr_tuple(T) when tuple_size(T) =:= 1 ->
    [<<"(">>, repr_iodata(element(1, T)), <<",)">>];
repr_tuple(T) ->
    Items = [repr_iodata(element(I, T)) || I <- lists:seq(1, tuple_size(T))],
    [<<"(">>, join_items(Items), <<")">>].

repr_map(M) ->
    %% Erlang maps have no insertion order (Python dicts do); keep maps:to_list/1's
    %% order rather than inventing a text sort for the rendered keys.
    Items = [
        [repr_iodata(K), <<": ">>, repr_iodata(V)]
        || {K, V} <- maps:to_list(M)
    ],
    [<<"{">>, join_items(Items), <<"}">>].

%% Python's repr chooses single quotes unless that would need escaping a quote
%% that could instead be the delimiter, and keeps printable Unicode as is.
repr_string(Bin) ->
    case unicode:characters_to_list(Bin) of
        Chars when is_list(Chars) -> repr_string_chars(Chars);
        _ -> io_lib:format("~p", [Bin])
    end.

repr_string_chars(Chars) ->
    Quote = case lists:member($', Chars) andalso not lists:member($", Chars) of
        true -> $";
        false -> $'
    end,
    [<<Quote>>, [repr_char(C, Quote) || C <- Chars], <<Quote>>].

repr_char($\\, _Quote) -> <<"\\\\">>;
repr_char(Quote, Quote) -> <<$\\, Quote>>;
repr_char($\n, _Quote) -> <<"\\n">>;
repr_char($\r, _Quote) -> <<"\\r">>;
repr_char($\t, _Quote) -> <<"\\t">>;
repr_char(C, _Quote) when C >= 32, C < 127 -> <<C>>;
repr_char(C, _Quote) ->
    case unicode_printable(C) of
        true -> <<C/utf8>>;
        false -> repr_escape(C)
    end.

repr_escape(C) when C < 256 -> [<<"\\x">>, repr_hex(C, 2)];
repr_escape(C) when C < 65536 -> [<<"\\u">>, repr_hex(C, 4)];
repr_escape(C) -> [<<"\\U">>, repr_hex(C, 8)].

repr_hex(C, Width) ->
    Digits = string:lowercase(integer_to_list(C, 16)),
    [lists:duplicate(Width - erlang:length(Digits), $0), Digits].

%% Python str.isprintable(): everything except the C* categories, Zl/Zp and
%% all separators other than an ordinary space.
unicode_printable(C) ->
    case unicode_util:category(C) of
        {separator, space} -> C =:= 32;
        {separator, _} -> false;
        {other, control} -> false;
        {other, format} -> false;
        {other, private} -> false;
        {other, not_assigned} -> false;
        {other, surrogate} -> false;
        _ -> true
    end.

%% Atoms are written as their capitalized Eel spelling: Ok, MyError, True.
%% If a name has no unambiguous CamelCase spelling (a_b, x_y_z), the
%% underscore-preserving capitalized form is tried next (A_B, X_Y_Z); an atom
%% that has no Eel literal falls back to Erlang syntax.
repr_atom(A) ->
    Chars = unicode:characters_to_list(atom_to_binary(A, utf8)),
    case is_snake_atom(Chars) of
        true ->
            Parts = string:split(Chars, "_", all),
            Camel = lists:append([capitalize_part(P) || P <- Parts]),
            case snake_case_chars(Camel) =:= Chars
                 andalso is_eel_atom_spelling(Camel)
                 andalso not is_python_constant_spelling(Camel) of
                true -> Camel;
                false ->
                    Underscored = lists:flatten(
                        lists:join("_", [capitalize_part(P) || P <- Parts])
                    ),
                    case snake_case_chars(Underscored) =:= Chars
                         andalso is_eel_atom_spelling(Underscored)
                         andalso not is_python_constant_spelling(Underscored) of
                        true -> Underscored;
                        false -> io_lib:format("~p", [A])
                    end
            end;
        false -> io_lib:format("~p", [A])
    end.

is_snake_atom([C | Rest]) ->
    is_identifier_start(C) andalso is_snake_atom_rest(Rest);
is_snake_atom(_) -> false.

is_python_constant_spelling("True") -> true;
is_python_constant_spelling("False") -> true;
is_python_constant_spelling("None") -> true;
is_python_constant_spelling(_) -> false.

is_identifier_start(C) ->
    case unicode_util:category(C) of
        {letter, _} -> true;
        _ -> false
    end.

is_snake_atom_rest([]) -> true;
is_snake_atom_rest([C | Rest]) ->
    is_identifier_continue(C) andalso is_snake_atom_rest(Rest).

is_identifier_continue(C) when C =:= $_ -> true;
is_identifier_continue(C) ->
    case unicode_util:category(C) of
        {letter, _} -> true;
        {mark, _} -> true;
        {number, decimal} -> true;
        _ -> false
    end.

%% A capitalized identifier is an Eel atom literal. Python's str.isupper() is
%% false for titlecase letters, so this check accepts only Lu as the first character.
is_eel_atom_spelling([C | Rest]) ->
    is_uppercase_letter(C) andalso is_snake_atom_rest(Rest);
is_eel_atom_spelling(_) -> false.

is_uppercase_letter(C) ->
    case unicode_util:category(C) of
        {letter, uppercase} -> true;
        _ -> false
    end.

capitalize_part([]) -> [];
capitalize_part([C | Rest]) when C >= $a, C =< $z -> [C - 32 | Rest];
capitalize_part([C | Rest]) -> string:uppercase([C]) ++ Rest.

%% The same conversion as frontend.snake_case/1: used only to check that the
%% chosen spelling really decodes back to the atom.
snake_case_chars(Chars) ->
    string:lowercase(insert_word_breaks(Chars)).

insert_word_breaks([]) -> [];
insert_word_breaks([C | Rest]) -> [C | insert_word_breaks_after(C, Rest)].

insert_word_breaks_after(_Prev, []) -> [];
insert_word_breaks_after(Prev, [C | Rest] = All) ->
    Boundary = is_upper_ascii(C) andalso
        (is_lower_or_digit(Prev) orelse starts_lower(Rest)),
    case Boundary of
        true -> [$_ | insert_word_breaks(All)];
        false -> [C | insert_word_breaks_after(C, Rest)]
    end.

is_upper_ascii(C) -> C >= $A andalso C =< $Z.
is_lower_or_digit(C) ->
    (C >= $a andalso C =< $z) orelse (C >= $0 andalso C =< $9).
starts_lower([C | _]) -> C >= $a andalso C =< $z;
starts_lower([]) -> false.


%% Python float repr: the shortest round-trip digits (the same ones
%% float_to_binary/2 gives) with Python's layout: scientific notation for
%% decimal exponents below -4 or at least 16, always `1.0` for whole floats
%% that are written in fixed notation.
repr_float(Float) ->
    Text = binary_to_list(float_to_binary(Float, [short])),
    {Sign, Rest0} = case Text of
        [$- | R] -> {"-", R};
        _ -> {"", Text}
    end,
    {Mantissa, Exp} = case string:split(Rest0, "e") of
        [M] -> {M, 0};
        [M, E] -> {M, list_to_integer(E)}
    end,
    {IntPart, FracPart} = case string:split(Mantissa, ".") of
        [I] -> {I, ""};
        [I, F] -> {I, F}
    end,
    {Digits1, Point1} = strip_leading_zeros(
        IntPart ++ FracPart, erlang:length(IntPart), 0
    ),
    Digits = string:trim(Digits1, trailing, "0"),
    case Digits of
        "" -> Sign ++ "0.0";
        _ ->
            Exp10 = Point1 - 1 + Exp,
            if Exp10 < -4 orelse Exp10 >= 16 ->
                    Sign ++ scientific_mantissa(Digits)
                        ++ "e" ++ exponent_text(Exp10);
               true ->
                    fixed_float(Sign, Digits, Exp10)
            end
    end.

strip_leading_zeros([$0 | Rest], Point, N) ->
    strip_leading_zeros(Rest, Point, N + 1);
strip_leading_zeros(Rest, Point, N) -> {Rest, Point - N}.

scientific_mantissa([D]) -> [D];
scientific_mantissa([D | Rest]) -> [D, $. | Rest].

exponent_text(E) when E < 0 ->
    "-" ++ pad_exponent(integer_to_list(-E));
exponent_text(E) -> "+" ++ pad_exponent(integer_to_list(E)).

pad_exponent([_, _ | _] = Digits) -> Digits;
pad_exponent(Digits) -> [$0 | Digits].

fixed_float(Sign, Digits, E) when E >= 0 ->
    N = erlang:length(Digits),
    if E + 1 >= N ->
            Sign ++ Digits
                ++ lists:duplicate(E + 1 - N, $0) ++ ".0";
       true ->
            {Head, Tail} = lists:split(E + 1, Digits),
            Sign ++ Head ++ "." ++ Tail
    end;
fixed_float(Sign, Digits, E) ->
    Sign ++ "0." ++ lists:duplicate(-E - 1, $0) ++ Digits.
