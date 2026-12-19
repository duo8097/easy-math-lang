"""Evaluator tests for the interactive REPL (numeric and symbolic)."""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src'))

import pytest

from compiler.repl import ReplError, ReplSession, evaluate_text


def evaluate(text, session=None, mode=None):
    session = session or ReplSession()
    result = evaluate_text(session, text, mode=mode)
    assert result is not None, f'{text!r} produced no result'
    return result


def show(text, session=None, mode=None):
    return evaluate(text, session, mode).format()


def value(text, session=None, mode=None):
    return evaluate(text, session, mode).value


# ----------------------------------------------------------------------
# Numeric backend
# ----------------------------------------------------------------------


@pytest.mark.parametrize('source,expected', [
    ('1 + 2', '3'),
    ('2 + 3 * 4', '14'),
    ('(2 + 3) * 4', '20'),
    ('2^10', '1024'),
    ('10 / 4', '5/2'),
    ('-3 + 1', '-2'),
    ('100,000 + 1', '100001'),
])
def test_numeric_arithmetic(source, expected):
    assert show(source) == expected


def test_numeric_functions_use_the_compiler_whitelist():
    assert show('sin(pi / 2)') == '1'
    assert show('sqrt(16)') == '4'
    assert show('cbrt(27)') == '3'
    assert show('log(1000)') == '3'
    assert show('ln(e)') == '1'
    assert show('abs(-4)') == '4'


def test_math_commands_evaluate_from_the_registry():
    assert show('*frac(1; 2)') == '1/2'
    assert show('*fraction(3; 4)') == '3/4'
    assert show('*pow(2; 8)') == '256'
    assert show('*sqrt(81)') == '9'
    assert show('*root(3; 27)') == '3'
    assert show('*binom(5; 2)') == '10'
    assert show('*sum(k=1; 5; k^2)') == '55'
    assert show('*prod(k=1; 5; k)') == '120'


def test_vector_and_matrix_commands():
    np = pytest.importorskip('numpy')
    vector = value('*vec(1; 2; 3)')
    assert isinstance(vector, np.ndarray)
    assert vector.shape == (3, 1)
    assert vector.tolist() == [[1], [2], [3]]

    matrix = value('*matrix(1; 2 | 3; 4)')
    assert matrix.tolist() == [[1, 2], [3, 4]]
    assert show('*det(1; 2 | 3; 4)') == '-2'


def test_matrix_multiplication_operator():
    np = pytest.importorskip('numpy')
    result = value('*matrix(1; 2 | 3; 4) @ *matrix(5; 6 | 7; 8)')
    assert isinstance(result, np.ndarray)
    assert result.tolist() == [[19, 22], [43, 50]]


def test_det_accepts_a_nested_matrix_command():
    assert show('*det(*matrix(1; 2 | 3; 4))') == '-2'


def test_quoted_command_text_is_not_expanded():
    from compiler.repl.evaluator import expand_commands

    session = ReplSession()
    text = "det('*matrix(1; 2 | 3; 4)')"
    assert expand_commands(session, text) == text


def test_finite_sets_still_evaluate():
    assert show('*set(1; 2; 3)') == '{1, 2, 3}'


def test_vectors_elementwise_and_dot():
    np = pytest.importorskip('numpy')
    assert value('*vec(1; 2) + *vec(3; 4)').tolist() == [[4], [6]]
    assert value('dot(*vec(1; 2), *vec(3; 4))') == 11


# ----------------------------------------------------------------------
# Input conveniences: implicit multiplication and separators
# ----------------------------------------------------------------------


def test_implicit_multiplication():
    session = ReplSession()
    session.set_variable('x', 5)
    assert show('2x', session) == '10'
    assert show('3(x + 1)', session) == '18'
    assert show('(1 + 2)(3 + 4)', session) == '21'
    assert show('(1 + 2)2', session) == '6'
    assert show('2sin(0)', session) == '0'
    assert show('x(2)', session) == '10'


def test_implicit_multiplication_with_constants():
    text = show('2pi')
    assert text.startswith('6.283')
    assert show('2e').startswith('5.436')


def test_implicit_multiplication_keeps_scientific_notation():
    assert show('2e3') == '2000'


def test_implicit_multiplication_ignores_spaces_between_factors():
    session = ReplSession()
    session.set_variable('x', 5)
    assert show('2 x', session) == '10'


def test_closing_paren_multiplies_before_a_function():
    session = ReplSession()
    session.set_variable('x', 2)
    assert show('(x + 1)sin(0)', session) == '0'


def test_implicit_multiplication_before_a_user_function():
    session = ReplSession()
    evaluate_text(session, 'f(t) = t + 1')
    assert show('2f(3)', session) == '8'
    assert show('f(3)', session) == '4'


def test_implicit_multiplication_with_a_variable_named_like_a_function():
    session = ReplSession()
    evaluate_text(session, 'sqrt = 5')
    # A known function name stays a call even when a variable shadows it.
    assert show('sqrt(4)', session) == '2'


def test_multi_letter_names_are_never_split():
    session = ReplSession()
    session.set_variable('xy', 4)
    assert show('xy', session) == '4'
    session.set_variable('sinx', 7)
    assert show('sinx', session) == '7'


def test_unknown_function_call_is_not_split():
    with pytest.raises(ReplError) as info:
        evaluate_text(ReplSession(), 'foo(3)')
    assert info.value.kind == 'NameError'
    assert 'foo' in str(info.value)


def test_defined_variable_before_paren_multiplies():
    session = ReplSession()
    session.set_variable('foo', 3)
    assert show('foo(3)', session) == '9'


def test_semicolon_separates_plain_call_arguments():
    assert show('max(1; 2)') == '2'
    assert show('root(3; 27)') == '3'
    # No space after ';': the separator must not become a thousands comma.
    assert show('max(1;234)') == '234'


def test_comma_and_semicolon_separators_are_equivalent():
    session = symbolic_session()
    assert show('solve(x^2 - 4, x)', session) == show('solve(x^2 - 4; x)', session)
    assert show('limit(sin(x)/x, x, 0)', session) == '1'
    assert show('limit(sin(x)/x; x; 0)', session) == '1'
    assert show('diff(x^3, x)', session) == '3*x^2'
    assert show('diff(x^3; x)', session) == '3*x^2'
    assert show('integrate(x^2, x)', session) == 'x^3/3'
    assert show('integrate(x^2; x)', session) == 'x^3/3'


def test_semicolon_separates_symbolic_call_arguments():
    session = symbolic_session()
    assert show('solve(x^2 - 4; x)', session) == 'x = -2, x = 2'
    assert show('limit(sin(x)/x; x; 0)', session) == '1'
    assert show('diff(x^3; x)', session) == '3*x^2'
    assert show('integrate(x^2; x)', session) == 'x^3/3'


def test_math_commands_accept_both_separators():
    session = symbolic_session()
    assert show('*diff(x^3, x)', session) == show('*diff(x^3; x)', session)
    assert show('*int(x^2, x)', session) == show('*int(x^2; x)', session)


def test_raw_command_text_keeps_its_semicolons():
    assert value('*vec(1; 2; 3)').tolist() == [[1], [2], [3]]
    assert value('*mat(1; 2 | 3; 4)').tolist() == [[1, 2], [3, 4]]
    assert show('*set(1; 2; 3)') == '{1, 2, 3}'
    assert show('*set(x; x > 0)', symbolic_session()) == 'ConditionSet(x, x > 0)'
    assert show('*frac(100,000; 2)') == '50000'


def test_separator_normalization_skips_quoted_text():
    from compiler.repl.normalize import normalize_separators

    quoted = "mat('1; 2 | 3; 4')"
    assert normalize_separators(quoted) == quoted
    assert normalize_separators('solve(a; b)') == 'solve(a, b)'


# ----------------------------------------------------------------------
# Variables, functions and ans
# ----------------------------------------------------------------------


def test_variables_and_ans():
    session = ReplSession()
    assert evaluate_text(session, 'a = 5') is None
    assert show('a * 2', session) == '10'
    assert show('2 + 3', session) == '5'
    assert show('ans * 2', session) == '10'
    assert session.variables['a'] == 5
    assert session.variables['ans'] == 10


def test_angle_bracket_variables_still_work():
    session = ReplSession()
    evaluate_text(session, 'width = 4')
    assert show('<width> + 1', session) == '5'


def test_undefined_angle_variable_is_reported():
    with pytest.raises(ReplError) as info:
        evaluate_text(ReplSession(), '<widht> + 2')
    assert info.value.kind == 'NameError'
    assert '<widht>' in str(info.value)
    assert info.value.col == 1


def test_calc_grouping_is_accepted():
    assert show('calc(1 + 2)') == '3'
    assert show('calc(2 * (3 + 1))') == '8'


def test_compare_is_not_an_assignment():
    session = ReplSession()
    evaluate_text(session, 'a = 5')
    assert show('a >= 5', session) == 'True'
    assert show('a == 5', session) == 'True'
    assert session.variables['a'] == 5


def test_function_definition_and_calls():
    session = ReplSession()
    assert evaluate_text(session, 'f(x) = x^2 + 1') is None
    assert show('f(3)', session) == '10'
    assert show('f(0) + f(1)', session) == '3'
    assert 'f' in session.functions


def test_function_with_two_parameters():
    session = ReplSession()
    evaluate_text(session, 'g(a, b) = a * b + 1')
    assert show('g(3, 4)', session) == '13'


def test_bad_definition_does_not_change_state():
    session = ReplSession()
    with pytest.raises(ReplError):
        evaluate_text(session, 'f(x) = ')
    assert 'f' not in session.functions


def test_cannot_redefine_builtin_function():
    with pytest.raises(ReplError) as info:
        evaluate_text(ReplSession(), 'sin(x) = x')
    assert 'built-in' in str(info.value)


# ----------------------------------------------------------------------
# Symbolic backend
# ----------------------------------------------------------------------


def symbolic_session():
    pytest.importorskip('sympy')
    return ReplSession(mode='symbolic')


def test_auto_mode_goes_symbolic_for_free_symbols():
    pytest.importorskip('sympy')
    result = evaluate('x + 1')
    assert result.mode == 'symbolic'
    assert result.format() == 'x + 1'


def test_symbolic_commands():
    session = symbolic_session()
    assert show('diff(x^2, x)', session) == '2*x'
    assert show('integrate(x^2, x)', session) == 'x^3/3'
    assert show('solve(x^2 - 4, x)', session) == 'x = -2, x = 2'
    assert show('simplify((x^2 - 1)/(x - 1))', session) == 'x + 1'
    assert show('expand((x + 1)^2)', session) == 'x^2 + 2*x + 1'
    assert show('factor(x^2 - 1)', session) == '(x - 1)*(x + 1)'
    assert show('limit(sin(x)/x, x, 0)', session) == '1'


def test_symbolic_commands_through_math_commands():
    session = symbolic_session()
    assert show('*diff(x^3; x)', session) == '3*x^2'
    assert show('*int(x^2; x)', session) == 'x^3/3'
    assert show('*sum(k=1; n; k)', session) == 'n^2/2 + n/2'
    assert show('*lim(x -> 0; sin(x)/x)', session) == '1'


@pytest.mark.parametrize('bare,starred', [
    ('diff(x^3, x)', '*diff(x^3; x)'),
    ('derivative(x^3, x)', '*derivative(x^3; x)'),
    ('integrate(x^2, x)', '*integrate(x^2; x)'),
    ('integral(x^2, x)', '*integral(x^2; x)'),
    ('int(x^2, x)', '*int(x^2; x)'),
    ('limit(sin(x)/x, x, 0)', '*lim(x -> 0; sin(x)/x)'),
    ('lim(sin(x)/x, x, 0)', '*limit(x -> 0; sin(x)/x)'),
    ('solve(x^2 - 4, x)', '*solve(x^2 - 4; x)'),
    ('simplify((x^2 - 1)/(x - 1))', '*simplify((x^2 - 1)/(x - 1))'),
    ('expand((x + 1)^2)', '*expand((x + 1)^2)'),
    ('factor(x^2 - 1)', '*factor(x^2 - 1)'),
])
def test_symbolic_operations_have_bare_and_starred_forms(bare, starred):
    session = symbolic_session()
    assert show(bare, session) == show(starred, session)


def test_solve_accepts_an_equation():
    session = symbolic_session()
    assert show('solve(x^2 = 4, x)', session) == 'x = -2, x = 2'


def test_solve_shows_the_variable_name():
    session = symbolic_session()
    assert show('solve(x^2 - 5*x + 6, x)', session) == 'x = 2, x = 3'
    assert show('solve(x^2 + 1, x)', session) == 'x = -I, x = I'


def test_exact_decimals_hide_float_noise():
    session = symbolic_session()
    assert show('0.1 + 0.2', session) == '3/10'
    assert show('1/3 + 0.1', session) == '13/30'


def test_float_mode_still_rounds_noise():
    session = symbolic_session()
    session.set_option('float')
    assert show('0.1 + 0.2', session) == '0.3'
    assert show('1/3 + 0.1', session) == '0.433333333333'


def test_matrices_keep_an_aligned_grid():
    session = symbolic_session()
    assert show('*vec(1; 20; 3)', session) == '[ 1]\n[20]\n[ 3]'
    assert show('*matrix(1; 20 | 300; 4)', session) == (
        '[  1  20]\n[300   4]')


def test_unevaluated_result_gets_a_note():
    session = symbolic_session()
    text = show('integrate(x^x, x)', session)
    assert 'Integral' in text
    assert 'returned unevaluated' in text


def test_exact_form_and_decimal_approximation():
    session = symbolic_session()
    text = show('sqrt(2)', session)
    assert text.startswith('sqrt(2)')
    assert '1.41421356237' in text
    assert '≈' in text


def test_symbolic_matrix_determinant():
    session = symbolic_session()
    assert show('*det(x; 1 | 2; 3)', session) == '3*x - 2'


def test_symbolic_nested_matrix_determinant():
    session = symbolic_session()
    assert show('*det(*matrix(x; 1 | 2; 3))', session) == '3*x - 2'


def test_auto_mode_sees_symbols_in_quoted_fragments():
    pytest.importorskip('sympy')
    assert show('*sum(k=1; 5; x*k)') == '15*x'
    assert show('*prod(k=1; 3; x + k)') == '(x + 1)*(x + 2)*(x + 3)'


def test_symbolic_sets_use_braces():
    session = symbolic_session()
    assert show('*set(1; 2; 3)', session) == '{1, 2, 3}'


def test_set_builder_uses_a_condition_set():
    session = symbolic_session()
    assert show('*set(x ; x > 0)', session) == 'ConditionSet(x, x > 0)'


def test_set_builder_needs_symbolic_mode():
    with pytest.raises(ReplError) as info:
        evaluate_text(ReplSession(mode='numeric'), '*set(x ; x > 0)')
    assert 'set-builder' in str(info.value).lower()


def test_symbolic_extra_missing_message(monkeypatch):
    from compiler.repl import evaluator, symbolic

    def unavailable():
        raise symbolic.SymbolicUnavailable()

    monkeypatch.setattr(symbolic, 'load_sympy', unavailable)
    with pytest.raises(ReplError) as info:
        evaluate_text(ReplSession(), 'x + 1')
    message = str(info.value)
    assert 'easy-math-lang[symbolic]' in message
    assert info.value.hint


def test_numeric_still_works_without_symbolic_extra(monkeypatch):
    from compiler.repl import symbolic

    def unavailable():
        raise symbolic.SymbolicUnavailable()

    monkeypatch.setattr(symbolic, 'load_sympy', unavailable)
    session = ReplSession(mode='numeric')
    assert show('1 + 2', session) == '3'


# ----------------------------------------------------------------------
# Friendly failures
# ----------------------------------------------------------------------


def test_command_without_eval_rule_is_not_evaluable():
    with pytest.raises(ReplError) as info:
        evaluate_text(ReplSession(), '*hat(x)')
    assert 'not evaluable' in str(info.value)
    assert 'display only' in info.value.hint


def test_unknown_command_reports_a_hint():
    with pytest.raises(ReplError) as info:
        evaluate_text(ReplSession(), '*nope(1)')
    assert 'unknown command' in str(info.value)
    assert info.value.hint


def test_unknown_command_suggests_a_close_name():
    with pytest.raises(ReplError) as info:
        evaluate_text(ReplSession(), '*sqr(4)')
    assert 'Did you mean *sqrt' in info.value.hint


def test_unknown_function_suggests_a_close_name():
    with pytest.raises(ReplError) as info:
        evaluate_text(ReplSession(), 'sinn(0)')
    assert info.value.kind == 'NameError'
    assert 'Did you mean sin' in info.value.hint


def test_unknown_name_in_numeric_mode():
    with pytest.raises(ReplError) as info:
        evaluate_text(ReplSession(mode='numeric'), 'q + 1')
    assert info.value.kind == 'NameError'


def test_division_by_zero_is_a_friendly_error():
    with pytest.raises(ReplError) as info:
        evaluate_text(ReplSession(), '1 / 0')
    assert info.value.kind == 'ZeroDivisionError'


def test_syntax_error_carries_position():
    with pytest.raises(ReplError) as info:
        evaluate_text(ReplSession(), '1 + * 2')
    assert info.value.kind == 'SyntaxError'
    assert info.value.line == 1
    assert info.value.col


@pytest.mark.parametrize('source,message', [
    ('2 3', 'did you mean 2*3?'),
    ('1 + * 2', 'two operators in a row'),
    ('2..3', 'did you mean 2.3?'),
    ('1_', 'invalid number'),
    ('sin(', 'unclosed bracket'),
])
def test_python_syntax_messages_are_translated(source, message):
    with pytest.raises(ReplError) as info:
        evaluate_text(ReplSession(), source)
    assert message in info.value.message


def test_command_error_points_at_the_offending_token():
    with pytest.raises(ReplError) as info:
        evaluate_text(ReplSession(), '*frac(1; 0)')
    assert info.value.kind == 'ZeroDivisionError'
    assert info.value.col == 10


def test_expanded_command_syntax_error_points_into_the_line():
    with pytest.raises(ReplError) as info:
        evaluate_text(ReplSession(), '*pow(2; +)')
    assert 'missing expression' in info.value.message
    assert info.value.col == 9


def test_nested_command_argument_error_is_rebased():
    with pytest.raises(ReplError) as info:
        evaluate_text(ReplSession(), '*sum(k=1; 5; k+)')
    assert 'incomplete expression' in info.value.message
    assert info.value.col == 15
