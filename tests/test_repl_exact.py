"""Exact-number tests for the interactive REPL.

The REPL starts in exact mode: rational arithmetic stays a fraction and
only irrational results fall back to a decimal. ``:mode float`` restores
the old decimal behavior.
"""

import io
import os
import sys
from fractions import Fraction

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src'))

import pytest

from compiler.repl import ReplError, ReplSession, ReplShell, evaluate_text


def show(text, session=None, mode=None):
    session = session or ReplSession()
    return evaluate_text(session, text, mode=mode).format()


def run_session(text, session=None):
    out, err = io.StringIO(), io.StringIO()
    shell = ReplShell(
        session or ReplSession(), stdin=io.StringIO(text), stdout=out,
        stderr=err, use_prompt_toolkit=False)
    shell.run()
    return out.getvalue(), err.getvalue()


def symbolic_session():
    pytest.importorskip('sympy')
    return ReplSession(mode='symbolic')


# ----------------------------------------------------------------------
# Exact arithmetic
# ----------------------------------------------------------------------


@pytest.mark.parametrize('source,expected', [
    ('1/2', '1/2'),
    ('1/3 + 1/6', '1/2'),
    ('6/3', '2'),
    ('0.5 + 1/3', '5/6'),
    ('1/3 + 0.1', '13/30'),
    ('0.1 + 0.2', '3/10'),
    ('-2/4', '-1/2'),
    ('1/-2', '-1/2'),
    ('4/2', '2'),
])
def test_exact_rationals(source, expected):
    assert show(source) == expected


@pytest.mark.parametrize('source,expected', [
    ('(2/3)^2', '4/9'),
    ('(2/3)^-2', '9/4'),
    ('2^-3', '1/8'),
    ('2^10', '1024'),
    ('(1/2)^0', '1'),
])
def test_exact_powers(source, expected):
    assert show(source) == expected


def test_perfect_roots_stay_exact():
    assert show('sqrt(9)') == '3'
    assert show('sqrt(1/4)') == '1/2'
    assert show('cbrt(27)') == '3'
    assert show('root(3; 27)') == '3'
    assert show('root(2; 16/9)') == '4/3'


@pytest.mark.parametrize('source,prefix', [
    ('sqrt(2)', '1.414'),
    ('pi', '3.141'),
    ('e', '2.718'),
    ('sin(1)', '0.841'),
    ('root(3; 2)', '1.259'),
])
def test_irrational_results_fall_back_to_decimals(source, prefix):
    text = show(source)
    assert text.startswith(prefix)
    assert '/' not in text


def test_exact_values_survive_variables_and_ans():
    session = ReplSession()
    evaluate_text(session, 'a = 1/3')
    assert session.variables['a'] == Fraction(1, 3)
    assert show('a + 1/6', session) == '1/2'
    assert session.variables['ans'] == Fraction(1, 2)
    assert show('ans * 2', session) == '1'


def test_existing_input_conveniences_stay_exact():
    session = ReplSession()
    session.set_variable('x', Fraction(1, 2))
    assert show('2x', session) == '1'
    assert show('*fraction(1; 3) + 1/6', session) == '1/2'
    assert show('max(1/2; 2/3)', session) == '2/3'


def test_numeric_collections_still_work_in_exact_mode():
    np = pytest.importorskip('numpy')
    session = ReplSession()
    assert show('*det(1; 2 | 3; 4)', session) == '-2'
    vector = evaluate_text(session, '*vec(1/2; 1)').value
    assert isinstance(vector, np.ndarray)
    assert vector.shape == (2, 1)
    assert vector.dtype.kind == 'f'


# ----------------------------------------------------------------------
# Mode switching
# ----------------------------------------------------------------------


def test_default_number_mode_is_exact():
    session = ReplSession()
    assert session.number_mode == 'exact'
    assert show('1/2', session) == '1/2'


def test_float_mode_restores_decimals_and_back():
    session = ReplSession()
    session.set_option('float')
    assert show('1/2', session) == '0.5'
    assert show('10/4', session) == '2.5'
    assert show('0.1 + 0.2', session) == '0.3'
    session.set_option('exact')
    assert show('1/2', session) == '1/2'


def test_float_mode_converts_stored_exact_values():
    session = ReplSession()
    evaluate_text(session, 'a = 1/2')
    evaluate_text(session, 'b = 1/4')
    session.set_option('float')
    assert show('a + 1', session) == '1.5'
    assert show('b + 1', session) == '1.25'


def test_backend_mode_and_number_mode_are_independent():
    session = ReplSession()
    session.set_option('numeric')
    assert (session.mode, session.number_mode) == ('numeric', 'exact')
    session.set_option('float')
    assert (session.mode, session.number_mode) == ('numeric', 'float')
    session.set_option('auto')
    assert (session.mode, session.number_mode) == ('auto', 'float')


def test_reset_returns_to_auto_and_exact():
    session = ReplSession()
    session.set_option('float')
    session.set_option('numeric')
    session.reset()
    assert session.mode == 'auto'
    assert session.number_mode == 'exact'


def test_mode_meta_command_switches_both_directions():
    out, err = run_session(
        ':mode\n:mode float\n1/2\n:mode exact\n1/2\n:mode\n:quit\n')
    assert err == ''
    assert 'Mode: auto (numbers: exact)' in out
    assert 'Mode: auto (numbers: float)' in out
    assert '0.5' in out
    assert '1/2' in out


def test_mode_meta_command_keeps_backend_modes():
    out, err = run_session(
        ':mode numeric\n:mode\n:mode symbolic\n:mode\n:quit\n')
    assert err == ''
    assert 'Mode: numeric (numbers: exact)' in out
    assert 'Mode: symbolic (numbers: exact)' in out


def test_mode_help_and_completion_include_exact_and_float():
    from compiler.repl import catalog
    from compiler.repl import shell as shell_module

    usage = catalog.META_HELP['mode'][1]
    assert 'exact' in usage and 'float' in usage
    assert ':mode' in shell_module._META_COMMANDS
    with pytest.raises(ValueError) as info:
        ReplSession().set_option('exac')
    assert 'exact' in str(info.value)


def test_mode_values_are_completed():
    pytest.importorskip('prompt_toolkit')
    from prompt_toolkit.completion import CompleteEvent
    from prompt_toolkit.document import Document

    from compiler.repl import shell as shell_module

    completer = shell_module._make_completer(['frac'])
    suggestions = [item.text for item in completer.get_completions(
        Document(':mode ex'), CompleteEvent())]
    assert suggestions == ['exact']


# ----------------------------------------------------------------------
# Symbolic backend
# ----------------------------------------------------------------------


def test_symbolic_exact_rationals_have_no_decimal_hint():
    session = symbolic_session()
    assert show('1/2', session) == '1/2'
    assert show('1/3 + 0.1', session) == '13/30'
    assert show('0.1 + 0.2', session) == '3/10'


def test_symbolic_irrationals_keep_form_and_approximation():
    session = symbolic_session()
    text = show('sqrt(2)', session)
    assert text.startswith('sqrt(2)')
    assert '≈' in text and '1.414' in text
    text = show('pi', session)
    assert text.startswith('pi')
    assert '≈' in text and '3.14159' in text


def test_symbolic_float_mode_restores_decimals():
    session = symbolic_session()
    session.set_option('float')
    assert show('0.1 + 0.2', session) == '0.3'


def test_exact_numeric_works_without_sympy(monkeypatch):
    from compiler.repl import symbolic

    def unavailable():
        raise symbolic.SymbolicUnavailable()

    monkeypatch.setattr(symbolic, 'load_sympy', unavailable)
    session = ReplSession()
    assert show('1/3 + 1/6', session) == '1/2'
    assert show('sqrt(1/4)', session) == '1/2'
    assert show('sqrt(2)').startswith('1.414')
    with pytest.raises(ReplError) as info:
        evaluate_text(ReplSession(mode='symbolic'), '1 + 1')
    assert info.value.kind == 'SymbolicError'


# ----------------------------------------------------------------------
# Decimal hint and limits
# ----------------------------------------------------------------------


def test_decimal_hint_is_off_by_default_and_can_toggle():
    session = ReplSession()
    assert show('1/3', session) == '1/3'
    session.toggle_decimal_hint()
    assert show('1/3', session) == '1/3  ≈ 0.333333333333'
    session.toggle_decimal_hint()
    assert show('1/3', session) == '1/3'


def test_decimal_hint_is_skipped_when_it_would_lie():
    session = ReplSession()
    session.toggle_decimal_hint()
    text = show('1/(10^100 + 1)', session)
    assert text == '1/' + str(10 ** 100 + 1)


def test_frac_meta_command_toggles_the_hint():
    out, err = run_session(':frac\n1/3\n:frac\n1/3\n:quit\n')
    assert err == ''
    assert 'Decimal hints: on.' in out
    assert '1/3  ≈ 0.333333333333' in out
    assert 'Decimal hints: off.' in out


@pytest.mark.parametrize('source', ['1/0', '1/(1/2 - 1/2)', '0^-1'])
def test_division_by_zero_keeps_the_error(source):
    with pytest.raises(ReplError) as info:
        evaluate_text(ReplSession(), source)
    assert info.value.kind == 'ZeroDivisionError'


def test_huge_exponents_are_refused():
    with pytest.raises(ReplError) as info:
        evaluate_text(ReplSession(), '2^(10^9)')
    assert 'exponent too large' in str(info.value)
    with pytest.raises(ReplError):
        evaluate_text(ReplSession(), '(10^100)^101')


def test_huge_root_index_is_short_circuited():
    from compiler.repl import numeric

    assert numeric._integer_nth_root(2, 10 ** 10) == 1
    assert show('root(10^10; 2)').startswith('1.0000000000')


def test_ordinary_large_powers_still_work():
    assert show('2^100') == str(2 ** 100)
