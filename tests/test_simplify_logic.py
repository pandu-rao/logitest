"""
Pytest test harness for LogiTest - tests sympy simplify_logic against ref.csv
Assumes ref.csv contains expressions in SymPy format (& | ~)
"""

import csv
from pathlib import Path
import re

import pytest
from sympy import symbols
from sympy import simplify_logic
from sympy.parsing.sympy_parser import parse_expr

REF_CSV = Path(__file__).parent / 'ref.csv'


def load_ref_cases():
    """Load expression/solution pairs from ref.csv"""
    cases = []
    with open(REF_CSV, newline='') as f:
        reader = csv.DictReader(f)
        for row in reader:
            cases.append((row['ref_exp'], row['ref_sol']))
    return cases


def parse_sympy_expr(expr_str):
    """Parse a SymPy-syntax boolean expression string into a SymPy expression."""
    atoms = sorted(set(re.findall(r'\b[a-zA-Z_][a-zA-Z0-9_]*\b', expr_str)))
    local_dict = {s: symbols(s) for s in atoms}
    return parse_expr(expr_str, local_dict=local_dict, evaluate=False)


def pytest_generate_tests(metafunc):
    if 'ref_exp' in metafunc.fixturenames and 'ref_sol' in metafunc.fixturenames:
        cases = load_ref_cases()
        ids = [f'expr_{i}' for i in range(len(cases))]
        metafunc.parametrize('ref_exp,ref_sol', cases, ids=ids)


def test_simplify_logic(ref_exp, ref_sol):
    """
    Parse ref_exp, run simplify_logic, compare to ref_sol.
    Mirrors the call in LogiTest.run():
        ref_sol = simplify_logic(exp, force=True)
    """
    exp = parse_sympy_expr(ref_exp)
    expected = parse_sympy_expr(ref_sol)

    result = simplify_logic(exp, force=True)

    assert result == expected, (
        f'\n  expression : {ref_exp}'
        f'\n  expected   : {ref_sol}'
        f'\n  got        : {result}'
    )
