"""Mod-driven command tests for the REPL evaluator."""

import io
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src'))

import pytest

from compiler.repl import ReplError, ReplSession, evaluate_text

MOD_WITH_EVAL = '''
[[commands]]
name = "double"
args = 1
aliases = ["dbl"]
typst = "$2 ({0})$"
eval = "2 * ({0})"
'''

MOD_NO_EVAL = '''
[[commands]]
name = "decorate"
args = 1
typst = "$underline({0})$"
'''

MOD_BAD_EVAL_FUNCTION = '''
[[commands]]
name = "evil"
args = 1
typst = "$({0})$"
eval = "__import__({0})"
'''

MOD_BAD_EVAL_SYNTAX = '''
[[commands]]
name = "broken"
args = 1
typst = "$({0})$"
eval = "(({0})"
'''

MOD_BAD_PLACEHOLDER = '''
[[commands]]
name = "off"
args = 1
typst = "$({0})$"
eval = "({1})"
'''


def write_mod(tmp_path, name, text):
    path = tmp_path / name
    path.write_text(text, encoding='utf-8')
    return path


def test_user_mod_eval_rule(tmp_path):
    session = ReplSession()
    path = write_mod(tmp_path, 'mods.toml', MOD_WITH_EVAL)
    session.load_mod(str(path))
    result = evaluate_text(session, '*double(21)')
    assert result.format() == '42'
    # Aliases come from the same registry entry.
    assert evaluate_text(session, '*dbl(5)').format() == '10'


def test_user_mod_without_eval_rule_is_not_evaluable(tmp_path):
    session = ReplSession()
    path = write_mod(tmp_path, 'mods.toml', MOD_NO_EVAL)
    session.load_mod(str(path))
    with pytest.raises(ReplError) as info:
        evaluate_text(session, '*decorate(1)')
    assert 'not evaluable' in str(info.value)
    assert 'display only' in info.value.hint


def test_user_mod_eval_cannot_call_arbitrary_names(tmp_path, capsys):
    session = ReplSession()
    path = write_mod(tmp_path, 'mods.toml', MOD_BAD_EVAL_FUNCTION)
    session.load_mod(str(path))
    err = capsys.readouterr().err
    assert 'invalid eval template' in err
    with pytest.raises(ReplError):
        evaluate_text(session, '*evil(1)')


def test_user_mod_eval_syntax_is_validated(tmp_path, capsys):
    session = ReplSession()
    path = write_mod(tmp_path, 'mods.toml', MOD_BAD_EVAL_SYNTAX)
    session.load_mod(str(path))
    assert 'invalid eval template' in capsys.readouterr().err


def test_user_mod_eval_placeholder_range_is_validated(tmp_path, capsys):
    session = ReplSession()
    path = write_mod(tmp_path, 'mods.toml', MOD_BAD_PLACEHOLDER)
    session.load_mod(str(path))
    err = capsys.readouterr().err
    assert 'invalid eval template' in err
    assert '{1}' in err


def test_eval_key_is_accepted_by_the_shared_loader():
    from compiler import command_registry as registry

    specs = registry.load_mod_text(
        MOD_WITH_EVAL, allow_builtin=False, source_name='t.toml')
    assert len(specs) == 1
    assert specs[0].eval == '2 * ({0})'


def test_default_commands_carry_eval_rules_where_expected():
    from compiler.command_registry import DEFAULT_REGISTRY

    assert DEFAULT_REGISTRY.commands['frac'].eval
    assert DEFAULT_REGISTRY.commands['sqrt'].eval
    assert DEFAULT_REGISTRY.commands['vec'].eval
    # Display-only commands deliberately have no evaluation rule.
    assert DEFAULT_REGISTRY.commands['hat'].eval is None


def test_every_default_eval_template_is_valid():
    from compiler.command_registry import DEFAULT_REGISTRY
    from compiler.repl.evaluator import validate_eval_template

    for spec in DEFAULT_REGISTRY.commands.values():
        if spec.eval is None:
            continue
        ok, message = validate_eval_template(spec.eval, spec.args)
        assert ok, f'{spec.name}: {message}'
