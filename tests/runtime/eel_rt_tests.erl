%% EUnit tables for the runtime.
-module(eel_rt_tests).
-include_lib("eunit/include/eunit.hrl").

truthy_test_() ->
    [
        ?_assertNot(eel_rt:truthy(false)),
        ?_assertNot(eel_rt:truthy(nil)),
        ?_assertNot(eel_rt:truthy(0)),
        ?_assertNot(eel_rt:truthy(0.0)),
        ?_assertNot(eel_rt:truthy(<<>>)),
        ?_assertNot(eel_rt:truthy([])),
        ?_assertNot(eel_rt:truthy({})),
        ?_assertNot(eel_rt:truthy(#{})),
        ?_assert(eel_rt:truthy(true)),
        ?_assert(eel_rt:truthy(1)),
        ?_assert(eel_rt:truthy(-1)),
        ?_assert(eel_rt:truthy(0.5)),
        ?_assert(eel_rt:truthy(<<"x">>)),
        ?_assert(eel_rt:truthy([0])),
        ?_assert(eel_rt:truthy({0})),
        ?_assert(eel_rt:truthy(#{a => 1})),
        ?_assert(eel_rt:truthy(ok))
    ].

add_test_() ->
    [
        ?_assertEqual(3, eel_rt:add(1, 2)),
        ?_assertEqual(<<"ab">>, eel_rt:add(<<"a">>, <<"b">>)),
        ?_assertEqual([1, 2], eel_rt:add([1], [2])),
        ?_assertError({bad_argument, add, [1, <<"a">>]}, eel_rt:add(1, <<"a">>))
    ].

merge_test_() ->
    [
        ?_assertEqual(#{x => 7, y => 1}, eel_rt:merge(#{x => 6, y => 1}, #{x => 7})),
        ?_assertEqual(#{x => 1}, eel_rt:merge(#{}, #{x => 1})),
        ?_assertEqual(#{}, eel_rt:merge(#{}, #{})),
        ?_assertError({bad_argument, merge, [#{x := 1}, []]},
                      eel_rt:merge(#{x => 1}, []))
    ].

mod_test_() ->
    [
        ?_assertEqual(1, eel_rt:mod(7, 3)),
        ?_assertEqual(2, eel_rt:mod(-7, 3)),
        ?_assertEqual(-2, eel_rt:mod(7, -3)),
        ?_assertEqual(0, eel_rt:mod(6, 3))
    ].

floordiv_test_() ->
    [
        ?_assertEqual(2, eel_rt:floordiv(7, 3)),
        ?_assertEqual(-3, eel_rt:floordiv(-7, 3)),
        ?_assertEqual(3, eel_rt:floordiv(7, 2)),
        ?_assertEqual(-4, eel_rt:floordiv(-7, 2)),
        ?_assertEqual(3.0, eel_rt:floordiv(7.5, 2))
    ].

pow_test_() ->
    [
        ?_assertEqual(1024, eel_rt:pow(2, 10)),
        ?_assertEqual(1, eel_rt:pow(5, 0)),
        ?_assertEqual(0.5, eel_rt:pow(2, -1))
    ].

logic_test_() ->
    [
        ?_assertEqual(false, eel_rt:not_(5)),
        ?_assertEqual(true, eel_rt:not_(0))
    ].

sequence_ordering_test_() ->
    [
        ?_assertEqual(true, eel_rt:lt([1, 2], [1, 3])),
        ?_assertEqual(true, eel_rt:lt([1], [1, 2])),
        ?_assertEqual(false, eel_rt:lt([1, 2], [1])),
        ?_assertEqual(true, eel_rt:le({1, "a"}, {1, "b"})),
        ?_assertEqual(true, eel_rt:gt({2}, {1, 9})),
        ?_assertEqual(true, eel_rt:ge([], [])),
        %% the reason names the incomparable elements, as Python's TypeError names their types
        ?_assertError({bad_compare, 1, <<"a">>}, eel_rt:lt([1], [<<"a">>])),
        ?_assertError({bad_compare, [1], {1}}, eel_rt:lt([1], {1}))
    ].

string_iteration_test_() ->
    [
        ?_assertEqual([<<"a">>, <<"b">>], eel_rt:iter(<<"ab">>)),
        ?_assertEqual([], eel_rt:iter(<<>>)),
        ?_assertEqual([<<"я"/utf8>>], eel_rt:iter(<<"я"/utf8>>))
    ].

containers_test_() ->
    [
        ?_assertEqual(30, eel_rt:at([10, 20, 30], -1)),
        ?_assertEqual(1, eel_rt:at(#{a => 1}, a)),
        ?_assertEqual(3, eel_rt:length([1, 2, 3])),
        ?_assertEqual(3, eel_rt:length({1, 2, 3})),
        ?_assertEqual(2, eel_rt:length(#{a => 1, b => 2})),
        ?_assertEqual(3, eel_rt:length(<<"абв"/utf8>>)),
        ?_assert(eel_rt:contains([1, 2], 2)),
        ?_assert(eel_rt:contains(#{a => 1}, a)),
        ?_assert(eel_rt:contains(<<"abc">>, <<"bc">>)),
        ?_assertError({bad_index, 5}, eel_rt:at([1], 5))
    ].

slice_test_() ->
    [
        ?_assertEqual([1, 2, 3], eel_rt:slice([0, 1, 2, 3, 4, 5], 1, 4, nil)),
        ?_assertEqual([5, 4, 3, 2, 1, 0], eel_rt:slice([0, 1, 2, 3, 4, 5], nil, nil, -1)),
        ?_assertEqual([4, 3, 2], eel_rt:slice([0, 1, 2, 3, 4, 5], 4, 1, -1)),
        ?_assertEqual([0, 2, 4], eel_rt:slice([0, 1, 2, 3, 4, 5], nil, nil, 2)),
        ?_assertEqual([], eel_rt:slice([0, 1, 2, 3, 4, 5], 1, 4, -1)),
        ?_assertEqual({1, 2, 3}, eel_rt:slice({0, 1, 2, 3, 4}, 1, 4, nil)),
        ?_assertEqual(<<1, 2, 3>>, eel_rt:slice(<<0, 1, 2, 3, 4>>, 1, 4, nil)),
        ?_assertEqual(<<"рив"/utf8>>, eel_rt:slice(<<"привет"/utf8>>, 1, 4, nil)),
        ?_assertEqual(<<"тевирп"/utf8>>, eel_rt:slice(<<"привет"/utf8>>, nil, nil, -1)),
        ?_assertError({bad_argument, slice, 0}, eel_rt:slice([1, 2], nil, nil, 0)),
        ?_assertError({bad_argument, slice, bad}, eel_rt:slice([1, 2], bad, nil, nil))
    ].

display_test_() ->
    [
        ?_assertEqual(<<"hello">>, eel_rt:str(<<"hello">>)),
        ?_assertEqual(<<"Ok">>, eel_rt:str(ok)),
        ?_assertEqual(<<"True">>, eel_rt:str(true)),
        ?_assertEqual(<<"None">>, eel_rt:str(nil)),
        ?_assertEqual(<<"(1, 2)">>, eel_rt:str({1, 2})),
        ?_assertEqual(<<"[1, 'a']">>, eel_rt:str([1, <<"a">>])),
        ?_assertEqual(<<"(Ok, 'a')">>, eel_rt:str({ok, <<"a">>})),
        ?_assertEqual(<<"{'a': 1}">>, eel_rt:str(#{<<"a">> => 1})),
        ?_assertEqual(<<"3.5">>, eel_rt:str(3.5)),
        ?_assertEqual(<<"1e+20">>, eel_rt:str(1.0e20)),
        %% a string is shown as it is; anything else exactly as repr shows it
        ?_assertEqual(
            eel_rt:repr({ok, [<<"a">>], #{1 => 2}, 2.5, nil}),
            eel_rt:str({ok, [<<"a">>], #{1 => 2}, 2.5, nil})
        ),
        %% print writes through the group leader
        ?_assertEqual(<<"{Ok: [1, 'a']}\n">>,
                      capture_print(fun() -> eel_rt:print(#{ok => [1, <<"a">>]}) end))
    ].

repr_test_() ->
    [
        ?_assertEqual(<<"Ok">>, eel_rt:repr(ok)),
        ?_assertEqual(<<"MyError">>, eel_rt:repr(my_error)),
        ?_assertEqual(<<"A_B">>, eel_rt:repr(a_b)),
        ?_assertEqual(<<"A__B">>, eel_rt:repr('a__b')),
        ?_assertEqual(<<"none">>, eel_rt:repr(none)),
        ?_assertEqual(<<"True">>, eel_rt:repr(true)),
        ?_assertEqual(<<"False">>, eel_rt:repr(false)),
        ?_assertEqual(<<"None">>, eel_rt:repr(nil)),
        ?_assertEqual(<<"'hello'">>, eel_rt:repr(<<"hello">>)),
        ?_assertEqual(<<"\"it's\"">>, eel_rt:repr(<<"it's">>)),
        ?_assertEqual(<<"'a\\'b\"c'">>, eel_rt:repr(<<"a'b\"c">>)),
        ?_assertEqual(<<"'a\\\\b\\n'">>, eel_rt:repr(<<"a\\b\n">>)),
        ?_assertEqual(<<"'\\x01\\x7f'">>, eel_rt:repr(<<1, 127>>)),
        ?_assertEqual(<<"'привет'"/utf8>>, eel_rt:repr(<<"привет"/utf8>>)),
        ?_assertEqual(<<"Привет"/utf8>>, eel_rt:repr('привет')),
        ?_assertEqual(<<"Привет_Мир"/utf8>>, eel_rt:repr('привет_мир')),
        ?_assertEqual(<<"Œuvre"/utf8>>, eel_rt:repr('œuvre')),
        ?_assertEqual(<<"[1, 'a', True]">>,
                      eel_rt:repr([1, <<"a">>, true])),
        ?_assertEqual(<<"(Ok, 1)">>, eel_rt:repr({ok, 1})),
        ?_assertEqual(<<"(Ok,)">>, eel_rt:repr({ok})),
        ?_assertEqual(<<"()">>, eel_rt:repr({})),
        ?_assertEqual(<<"{'a': 1}">>, eel_rt:repr(#{<<"a">> => 1})),
        ?_assertEqual(<<"{}">>, eel_rt:repr(#{})),
        ?_assertEqual(<<"1.0">>, eel_rt:repr(1.0)),
        ?_assertEqual(<<"1e+20">>, eel_rt:repr(1.0e20)),
        ?_assertEqual(<<"1e-05">>, eel_rt:repr(1.0e-5)),
        ?_assertEqual(<<"0.0001">>, eel_rt:repr(1.0e-4))
    ].

repr_map_order_test() ->
    Map = #{10 => <<"a">>, 2 => <<"b">>},
    Items = [
        [eel_rt:repr(K), <<": ">>, eel_rt:repr(V)]
        || {K, V} <- maps:to_list(Map)
    ],
    Expected = iolist_to_binary([<<"{">>, lists:join(<<", ">>, Items), <<"}">>]),
    ?assertEqual(Expected, eel_rt:repr(Map)).

count_test_() ->
    [
        ?_assertEqual(2, eel_rt:count([1, 2, 1], 1)),
        ?_assertEqual(0, eel_rt:count([1.0], 1)),
        ?_assertEqual(1, eel_rt:count({a, b, a}, b))
    ].

extended_methods_test_() ->
    [
        ?_assertEqual(2, eel_rt:method(find, <<"hello">>, [<<"l">>])),
        ?_assertEqual(3, eel_rt:method(rfind, <<"hello">>, [<<"l">>])),
        ?_assertEqual(-1, eel_rt:method(find, <<"hello">>, [<<"z">>])),
        ?_assertEqual(7, eel_rt:method(find, <<"привет мир"/utf8>>, [<<"мир"/utf8>>])),
        ?_assertEqual({<<"a">>, <<"=">>, <<"b=c">>},
                      eel_rt:method(partition, <<"a=b=c">>, [<<"=">>])),
        ?_assertEqual({<<>>, <<>>, <<"abc">>},
                      eel_rt:method(rpartition, <<"abc">>, [<<"-">>])),
        ?_assertEqual([<<"a">>, <<"b">>, <<"c,d">>],
                      eel_rt:method(split, <<"a,b,c,d">>, [<<",">>, 2])),
        ?_assertEqual([<<"a,b">>, <<"c">>],
                      eel_rt:method(rsplit, <<"a,b,c">>, [<<",">>, 1])),
        ?_assertEqual(<<"hello">>,
                      eel_rt:method(strip, <<"xxhelloxx">>, [<<"x">>])),
        ?_assertEqual(hello, eel_rt:method(to_atom, <<"hello">>, [])),
        ?_assertEqual([1, 2, 3], eel_rt:method(sort, [3, 1, 2], [])),
        ?_assertEqual([3, 2, 1], eel_rt:method(sort_desc, [3, 1, 2], [])),
        ?_assertEqual([1, 2, 3],
                      eel_rt:method(sort, [3, 1, 2], [fun(X) -> X end])),
        ?_assertEqual([2, 1], eel_rt:method(unique, [2, 1, 2, 1], [])),
        ?_assertEqual([1, 2, 3], eel_rt:method(flatten, [1, [2, [3]]], [])),
        ?_assertEqual({1, 2, 3}, eel_rt:method(reverse, {3, 2, 1}, [])),
        ?_assertEqual({3, 2, 1}, eel_rt:method(sort_desc, {1, 3, 2}, [])),
        ?_assertEqual(1, eel_rt:method(index, [5, 7], [7])),
        ?_assertError({not_found, 9}, eel_rt:method(index, [5, 7], [9])),
        ?_assertEqual(<<"a-b">>, eel_rt:method(join, <<"-">>, [[<<"a">>, <<"b">>]])),
        ?_assertError({bad_receiver, join, [<<"a">>, <<"b">>]},
                      eel_rt:method(join, [<<"a">>, <<"b">>], [<<"-">>])),
        ?_assertError({bad_receiver, find, 1},
                      eel_rt:method(find, 1, [<<"a">>])),
        ?_assertEqual({eel_app, kernel}, eel_rt:app(kernel)),
        ?_assertError({bad_argument, app, <<"kernel">>}, eel_rt:app(<<"kernel">>))
    ].

map_reduce_test_() ->
    [
        ?_assertEqual([2, 4, 6], eel_rt:map(fun(X) -> X * 2 end, [1, 2, 3])),
        %% tuples, strings and dict keys are iterable, and the result is a list
        ?_assertEqual([4, 2], eel_rt:map(fun(X) -> X * 2 end, {2, 1})),
        ?_assertEqual([<<"a">>, <<"b">>],
                      eel_rt:map(fun(C) -> C end, <<"ab">>)),
        ?_assertEqual([a], eel_rt:map(fun(K) -> K end, #{a => 1})),
        ?_assertEqual(6, eel_rt:reduce(fun(A, B) -> A + B end, [1, 2, 3])),
        ?_assertEqual(16, eel_rt:reduce(fun(A, B) -> A + B end, [1, 2, 3], 10)),
        ?_assertEqual(7, eel_rt:reduce(fun(A, B) -> A + B end, [], 7)),
        %% the accumulator is the first argument, as in Python's reduce
        ?_assertEqual(123,
                      eel_rt:reduce(fun(A, B) -> A * 10 + B end, [1, 2, 3])),
        ?_assertError({bad_argument, map, 1},
                      eel_rt:map(fun(X) -> X end, 1)),
        ?_assertError({bad_argument, map, 1},
                      eel_rt:map(1, [1])),
        ?_assertEqual([2, 4], eel_rt:filter(fun(X) -> X rem 2 =:= 0 end, [1, 2, 3, 4])),
        ?_assertEqual([1, 2, 3], eel_rt:filter(nil, [0, 1, false, 2, nil, 3])),
        ?_assertEqual([1, 2], eel_rt:filter(fun(X) -> X > 0 end, {0, 1, 2})),
        ?_assertError({bad_argument, filter, 1}, eel_rt:filter(1, [1])),
        ?_assertError({bad_argument, filter, 1}, eel_rt:filter(nil, 1)),
        ?_assertError({bad_argument, filter, 1}, eel_rt:filter(fun(X) -> X end, 1)),
        ?_assertError({bad_receiver, filter, [1]}, eel_rt:method(filter, [1], [fun(X) -> X end])),
        ?_assertError({bad_argument, reduce, []},
                      eel_rt:reduce(fun(A, B) -> A + B end, []))
    ].

capture_print(Fun) ->
    OldGL = erlang:group_leader(),
    Pid = spawn(fun() -> print_io_loop([]) end),
    erlang:group_leader(Pid, self()),
    try
        Fun(),
        Ref = make_ref(),
        Pid ! {take_print, self(), Ref},
        receive {print_reply, Ref, Bin} -> Bin after 2000 -> timeout end
    after
        erlang:group_leader(OldGL, self()),
        exit(Pid, kill)
    end.

print_io_loop(AccRev) ->
    receive
        {io_request, From, ReplyAs, Req} ->
            {Chunk, Reply} = io_chunk(Req),
            From ! {io_reply, ReplyAs, Reply},
            NewAcc = case Chunk of
                         <<>> -> AccRev;
                         _ -> [Chunk | AccRev]
                     end,
            print_io_loop(NewAcc);
        {take_print, From, Ref} ->
            From ! {print_reply, Ref, iolist_to_binary(lists:reverse(AccRev))},
            print_io_loop(AccRev)
    end.

io_chunk({put_chars, _Enc, Chars}) -> {unicode:characters_to_binary(Chars), ok};
io_chunk({put_chars, Chars}) -> {unicode:characters_to_binary(Chars), ok};
io_chunk({put_string, _Enc, S}) -> {unicode:characters_to_binary(S), ok};
io_chunk({put_string, S}) -> {unicode:characters_to_binary(S), ok};
io_chunk({format, _Enc, Fmt, Args}) -> {unicode:characters_to_binary(io_lib:format(Fmt, Args)), ok};
io_chunk({format, Fmt, Args}) -> {unicode:characters_to_binary(io_lib:format(Fmt, Args)), ok};
io_chunk(_) -> {<<>>, eof}.

catch_error(F) ->
    try F() of
        V -> {returned, V}
    catch
        C:R -> {C, R}
    end.

extra_iter_zip_test_() ->
    [
        ?_assertEqual([], eel_rt:zip([])),
        ?_assertEqual([{1, 10}, {2, 20}], eel_rt:zip([[1, 2, 3], [10, 20]])),
        ?_assertEqual([{1}, {2}], eel_rt:zip([[1, 2]])),
        ?_assertEqual([{a, <<"x">>}, {b, <<"y">>}], eel_rt:zip([{a, b}, <<"xy">>])),
        ?_assertEqual({error, {bad_argument, zip, 123}}, catch_error(fun() -> eel_rt:zip([123]) end)),
        ?_assertEqual([1, 2], eel_rt:iter({1, 2})),
        ?_assertEqual({error, {bad_generator, 5}}, catch_error(fun() -> eel_rt:iter(5) end)),
        ?_assertEqual([{5, a}, {6, b}], eel_rt:enumerate(5, {a, b})),
        ?_assertEqual([{0, <<"x">>}, {1, <<"y">>}], eel_rt:enumerate(0, <<"xy">>)),
        ?_assertEqual({error, {bad_argument, enumerate, [bad, [1]]}}, catch_error(fun() -> eel_rt:enumerate(bad, [1]) end)),
        ?_assertEqual(true, eel_rt:contains(<<"abc">>, <<>>)),
        ?_assertEqual(true, eel_rt:contains(<<>>, <<>>)),
        ?_assertEqual(true, eel_rt:contains([<<>>], <<>>)),
        ?_assertEqual(false, eel_rt:contains([1, 2], <<>>))
    ].

length_and_splitlines_test_() ->
    EAcute = unicode:characters_to_binary([$e, 16#301]),
    CRLF = unicode:characters_to_binary([13, 10]),
    SepStr = unicode:characters_to_binary([$a, 11, $b, 12, $c, 16#1C, $d, 16#1D, $e, 16#1E, $f, 16#85, $g, 16#2028, $h, 16#2029]),
    [
        ?_assertEqual(2, eel_rt:length(CRLF)),
        ?_assertEqual(2, eel_rt:length(EAcute)),
        ?_assertEqual([<<"a">>, <<"b">>, <<"c">>, <<"d">>, <<"e">>, <<"f">>, <<"g">>, <<"h">>], eel_rt:method(splitlines, SepStr, [])),
        ?_assertEqual([], eel_rt:method(splitlines, <<>>, [])),
        ?_assertEqual([<<>>], eel_rt:method(splitlines, <<"\n">>, [])),
        ?_assertEqual([<<"a">>, <<>>], eel_rt:method(splitlines, <<"a\n\n">>, []))
    ].
