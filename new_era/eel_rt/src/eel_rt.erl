%% eel_rt — the runtime of the eel language (see specs/architecture.md, "eel_rt").
%%
%% One module for the module build and the REPL. It holds the operations whose
%% semantics are Python's rather than Erlang's: truthiness, `+` over strings and
%% lists, ordering across types, `// % **`, iteration, indexing, `len`, `in` and
%% the Python-like value display of `print`.
%%
%% Cheap checks (a guard's truthiness) are inlined into the generated forms; the
%% functions here are the ones that need a call anyway.
-module(eel_rt).

-export([
    truthy/1, add/2, lt/2, le/2, gt/2, ge/2,
    mod/2, floordiv/2, pow/2,
    not_/1,
    iter/1, range/3, zip/2, enumerate/2, join/2,
    at/2, length/1, contains/2, count/2,
    print/1, str/1, str_tuple/1, str_map/1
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
iter(M) when is_map(M) -> maps:keys(M);
iter(L) when is_list(L) -> L;
iter(B) when is_binary(B) -> [<<C/utf8>> || C <- unicode:characters_to_list(B)];
iter(V) -> erlang:error({bad_generator, V}).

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

zip(A, B) when is_list(A), is_list(B) -> zip_(A, B, []);
zip(A, B) -> erlang:error({bad_argument, zip, [A, B]}).

zip_([X | Xs], [Y | Ys], Acc) -> zip_(Xs, Ys, [{X, Y} | Acc]);
zip_(_, _, Acc) -> lists:reverse(Acc).

enumerate(Start, L) when is_integer(Start), is_list(L) -> enum_(L, Start, []);
enumerate(Start, L) -> erlang:error({bad_argument, enumerate, [Start, L]}).

enum_([], _Index, Acc) -> lists:reverse(Acc);
enum_([X | Xs], Index, Acc) -> enum_(Xs, Index + 1, [{Index, X} | Acc]).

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

length(X) when is_binary(X) -> string:length(X);
length(X) when is_list(X) -> erlang:length(X);
length(X) when is_tuple(X) -> tuple_size(X);
length(X) when is_map(X) -> map_size(X);
length(X) -> erlang:error({bad_argument, length, X}).

contains(X, Y) when is_map(X) -> maps:is_key(Y, X);
contains(L, Y) when is_list(L) -> lists:member(Y, L);
contains(T, Y) when is_tuple(T) -> lists:member(Y, tuple_to_list(T));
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

%% --- print and the Python-like value display ---

%% The REPL sets `eel_out` in its process dictionary to capture what a cell prints;
%% in a module build there is no such entry and the text goes to stdout.
print(X) ->
    Text = str(X),
    case get(eel_out) of
        undefined -> io:format("~ts~n", [Text]);
        Acc -> put(eel_out, [$\n, Text | Acc])
    end,
    nil.

str(X) when is_binary(X) -> X;
str(true) -> <<"True">>;
str(false) -> <<"False">>;
str(nil) -> <<"None">>;
str(X) when is_atom(X) -> atom_to_binary(X, utf8);
str(X) when is_integer(X) -> integer_to_binary(X);
str(X) when is_float(X) -> float_to_binary(X, [short]);
str(X) when is_list(X) -> [<<"[">>, join_items([str(I) || I <- X]), <<"]">>];
str(X) when is_tuple(X) -> str_tuple(X);
str(X) when is_map(X) -> str_map(X);
str(X) when is_pid(X) -> io_lib:format("~p", [X]);
str(X) -> io_lib:format("~p", [X]).

str_tuple(T) when tuple_size(T) =:= 0 -> <<"()">>;
str_tuple(T) when tuple_size(T) =:= 1 ->
    [<<"(">>, str(element(1, T)), <<",)">>];
str_tuple(T) ->
    Items = [str(element(I, T)) || I <- lists:seq(1, tuple_size(T))],
    [<<"(">>, join_items(Items), <<")">>].

str_map(M) ->
    Pairs = lists:sort([{str(K), str(V)} || {K, V} <- maps:to_list(M)]),
    Items = [[K, <<": ">>, V] || {K, V} <- Pairs],
    [<<"{">>, join_items(Items), <<"}">>].

join_items(Items) -> lists:join(<<", ">>, Items).
