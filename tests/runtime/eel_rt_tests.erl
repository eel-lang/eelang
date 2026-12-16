%% EUnit tables for the runtime (specs/architecture.md, Verification).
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

display_test_() ->
    [
        ?_assertEqual(<<"ok">>, eel_rt:str(ok)),
        ?_assertEqual(<<"True">>, eel_rt:str(true)),
        ?_assertEqual(<<"None">>, eel_rt:str(nil)),
        ?_assertEqual(<<"(1, 2)">>, iolist_to_binary(eel_rt:str({1, 2}))),
        ?_assertEqual(<<"[1, a]">>, iolist_to_binary(eel_rt:str([1, <<"a">>])))
    ].

count_test_() ->
    [
        ?_assertEqual(2, eel_rt:count([1, 2, 1], 1)),
        ?_assertEqual(0, eel_rt:count([1.0], 1)),
        ?_assertEqual(1, eel_rt:count({a, b, a}, b))
    ].
