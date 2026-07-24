#!/usr/bin/env python3

"""
LogiTest
"""

from argparse import ArgumentParser
import csv
from datetime import datetime
import json
import os
from pathlib import Path
import random  # noqa
from random import choice, sample  # noqa
PROJECT_ROOT = Path(__file__).absolute().parents[1]
import sys; sys.path.append(str(PROJECT_ROOT))  # noqa

import llm  #noqa

from sympy import And, Not, Or, symbols, to_dnf, Xor  # noqa
from sympy import simplify_logic  # noqa
from sympy.core.sympify import SympifyError  # noqa
from sympy.logic.inference import satisfiable  # noqa

from tabulate import tabulate  # noqa
from tqdm import tqdm  # noqa

APP_NAME = 'logitest'

import logging  # noqa
logging.basicConfig(
    filename=f'logs/{APP_NAME}.log',
    filemode='a',
    level=logging.INFO,
    datefmt='%Y-%m-%dT%H:%M:%S',
    format='%(asctime)s %(filename)s:%(lineno)d %(levelname)s %(message)s',
)


def generate(atoms):
    """ Generate a random boolean expression """

    NUM_SYMBOLS, MIN_FRAGMENTS = 2, 5
    num_fragments = max(MIN_FRAGMENTS, len(atoms)) - 1

    exp = sample((And, Or), k=1)[0](*sample(atoms, k=NUM_SYMBOLS))

    for _ in range(num_fragments):
        exp = choice((And, Or))(*sample(atoms, k=1) + [exp])
        exp = [Not(exp), exp][int(choice((True, False)))]

    return exp


def py2sympy(expr):
    """ Translate boolean expression from Python to Sympy syntax. """

    return str(expr).replace('and', '&').replace('or', '|').replace('not', '~ ')


def sympy2py(expr):
    """ Translate boolean expression from SymPy to Python syntax. """

    return str(expr).replace('&', 'and').replace('|', 'or').replace('~', 'not ')


class Solver:
    PROVIDER = 'anthropic/'
    DEFAULT_MODEL = 'anthropic/claude-sonnet-4-6'

    EFFORT_NORMAL = 'No explanations. Only the final simplified form.'
    EFFORT_EXTRA = """
    Provide step-by-step explanations of your reasoning.
    Before outputting the final expression, verify it against the original:
      - Enumerate every variable appearing in the original expression.
      - If there are 8 or fewer variables, evaluate both the original and
        simplified expressions across all 2^n possible True/False assignments and
        confirm they match on every one. If there are more than 8 variables,
        evaluate at least 30 assignments, including all-True, all-False, and
        single-variable-True cases.
      - If any assignment disagrees, the simplification is incorrect: discard it
        and re-derive from the original expression rather than patching the wrong
        answer.
    """

    SYSTEM_PROMPT = """
    You are a mathematician well-versed in logic and set theory.
    Use Python boolean logic syntax.
    Output as Markdown. No emojis. No unicode.
    Ensure that the simplified expression is the entire last line of output.
    Do not enclose final expression in code blocks or Markdown formatting.
    """

    SCHEMA = llm.schema_dsl('expression, solution')

    MAIN_PROMPT = """
    Provide the simplest form of the following expression.
    {effort}
    {expression}
    """.strip()

    def __init__(self, *args, **kwargs):
        self.model = kwargs.get('model', self.DEFAULT_MODEL)
        assert self.model.startswith(self.PROVIDER)
        self.key = kwargs.get('key'); assert self.key  # noqa

        return

    def simplify(self, expression, extra_effort=False):
        """
        Simplify the expression using the specified model.
        """

        effort = self.EFFORT_EXTRA if extra_effort else self.EFFORT_NORMAL

        prompt = self.MAIN_PROMPT.format(effort=effort, expression=expression)

        model, key = self.model, self.key
        model = llm.get_model(model); model.key = key  # noqa

        system, schema = self.SYSTEM_PROMPT, self.SCHEMA
        result = model.prompt(prompt, system=system, schema=schema)
        result_json = json.loads(result.text())
        solution = result_json['solution']
        solution = solution.split('\n')[-1].strip().strip('`')
        logging.info(f'{expression=}'); logging.info(f'{solution=}')  # noqa

        return solution


class LogiTest:
    NUM_EXPRS = 1
    NUM_TRIES, MAX_TRIES = 1, 5
    DEFAULT_ATOMS, MAX_ATOMS = symbols('a, b, c'), 10
    DATA_DIR = PROJECT_ROOT / APP_NAME / 'data'

    def __init__(self, *args, **kwargs):
        self.model = kwargs.get('model', os.getenv('LOGITEST_LLM_MODEL'))
        self.key = kwargs.get('key') or os.getenv('LOGITEST_LLM_MODEL_API_KEY')
        _atoms = kwargs.get('atoms')
        _atoms = symbols(_atoms) if _atoms else self.DEFAULT_ATOMS
        self.atoms = _atoms[:self.MAX_ATOMS]
        self.num_exprs = kwargs.get('num_exprs', self.NUM_EXPRS)
        num_tries = kwargs.get('num_tries', self.NUM_TRIES)
        self.num_tries = min(num_tries, self.MAX_TRIES)
        self.seed = kwargs.get('seed')
        random.seed(self.seed)
        self.extra_effort = kwargs.get('extra_effort', False)
        self.include_defaults = kwargs.get('include_defaults', False)

        self.DATA_DIR.mkdir(parents=True, exist_ok=True)
        self.csv_file = self.DATA_DIR / f'{APP_NAME}.csv'

        return

    def run(self):
        """ Run the tests """

        a, b, c = self.DEFAULT_ATOMS
        DEFAULT_EXPRESSIONS = [
            (a & b & c) | (~a & b),
            (a & c) | (~a & b) | (b & c),
        ]

        exps = DEFAULT_EXPRESSIONS.copy() if self.include_defaults else []
        exps += [generate(self.atoms) for _ in range(self.num_exprs)]

        logging.info('---begin---')
        logging.info(f'exps: {exps}')

        solver = Solver(model=self.model, key=self.key)
        tables, extra_effort = [], self.extra_effort
        for i, exp in tqdm(enumerate(exps, start=1), total=len(exps)):
            is_correct = None
            ref_sol, llm_sol = simplify_logic(exp, force=True), ''
            py_exp = sympy2py(exp)
            for j in range(self.num_tries):
                llm_sol = solver.simplify(py_exp, extra_effort=extra_effort)
                sympy_exp = py2sympy(llm_sol)
                try:
                    llm_sol = to_dnf(sympy_exp)
                    is_correct = satisfiable(Xor(ref_sol, llm_sol)) is False
                    if is_correct:
                        break
                except SympifyError as e:
                    assert e
                    llm_sol = sympy_exp
                    continue

            logging.info(f'{exp=}')
            logging.info(f'{ref_sol=}')
            logging.info(f'{llm_sol=}')

            is_default = int(exp in DEFAULT_EXPRESSIONS)

            table = {}

            table['#'] = i
            table['timestamp'] = datetime.now().isoformat()
            table['is_default'] = is_default
            table['seed'] = None if is_default else self.seed
            table['expression'] = str(exp)
            table['ref_solution'] = str(ref_sol)
            table['llm_solution'] = str(llm_sol)
            table['model'] = self.model
            table['tries'] = j + 1
            table['extra_effort'] = int(extra_effort)
            table['result'] = int(bool(is_correct))

            tables.append(table)

        if not tables:
            logging.info('No results.'); print('No results.')  # noqa
            return 1

        total = len(tables)
        correct = sum(_['result'] for _ in tables)
        attempts = sum(_['tries'] for _ in tables)
        avg_tries = round(attempts / total, 2)
        accuracy = round(correct / total, 2)
        result = f'accuracy: {accuracy} | avg_tries: {avg_tries}'
        result += ' | ' + f'correct: {correct}/{total}'

        table = tabulate(tables, headers='keys', tablefmt='grid')
        logging.info('\n' + table); print(table)  # noqa
        [_.pop('#') for _ in tables]

        fieldnames = tables[0].keys()
        write_header = not self.csv_file.exists()
        write_header = write_header or not self.csv_file.stat().st_size
        with open(self.csv_file, 'a', newline='') as f:
            writer = csv.DictWriter(
                f, fieldnames=fieldnames, delimiter=',',
                quotechar='"', quoting=csv.QUOTE_NONNUMERIC,
            )

            if write_header:
                writer.writeheader()
            writer.writerows(tables)

        logging.info(result); print(result)  # noqa
        logging.info('===end===')

        return 0


def main():
    description = 'LogiTest'
    parser = ArgumentParser(description=description)
    parser.add_argument('-m', '--model', dest='model', type=str, default=Solver.DEFAULT_MODEL)
    parser.add_argument('-k', '--key', dest='key', type=str, default='')
    parser.add_argument('-a', '--atoms', dest='atoms', type=str, default='a, b, c')
    parser.add_argument('-n', '--num-exprs', dest='num_exprs', type=int, default=1)
    parser.add_argument('-t', '--num-tries', dest='num_tries', type=int, default=1)
    parser.add_argument('-s', '--seed', dest='seed', type=int, default=None)
    parser.add_argument(
        '-e', '--extra-effort', dest='extra_effort', action='store_true', default=False
    )
    parser.add_argument(
        '-d', '--include-defaults', dest='include_defaults', action='store_true', default=False
    )

    args = parser.parse_args()
    model, key = args.model, args.key
    atoms, num_exprs, num_tries, seed, extra_effort, include_defaults = (
        args.atoms, args.num_exprs, args.num_tries, args.seed,
        args.extra_effort, args.include_defaults,
    )

    retval = 0

    logitest = LogiTest(
        model=model, key=key,
        atoms=atoms, num_exprs=num_exprs, num_tries=num_tries, seed=seed,
        extra_effort=extra_effort, include_defaults=include_defaults,
    )

    try:
        retval = logitest.run()
    except (BrokenPipeError, KeyboardInterrupt) as e:
        assert e
        devnull = os.open(os.devnull, os.O_WRONLY)
        os.dup2(devnull, sys.stdout.fileno())
        retval = 1

    return retval


if __name__ == '__main__':
    retval = main()
    sys.exit(retval)
