# Interactive calculator (REPL)

`ezmath repl` opens a console where you type easy-math-lang expressions
and get results immediately - numeric or symbolic, without writing a
file or building a PDF.

```text
$ ezmath repl
>>> *frac(1 ; 2)
1/2
>>> x = 3
>>> x^2 + 1
10
```

<!-- toc -->
- [Start it](#start-it)
- [The same syntax as everywhere else](#the-same-syntax-as-everywhere-else)
  - [Implicit multiplication](#implicit-multiplication)
  - [Separators](#separators)
- [Numeric and symbolic modes](#numeric-and-symbolic-modes)
  - [Exact and float numbers](#exact-and-float-numbers)
  - [How results are printed](#how-results-are-printed)
  - [The symbolic extra](#the-symbolic-extra)
  - [Installing SymPy automatically (source runs)](#installing-sympy-automatically-source-runs)
- [Variables, functions and ans](#variables-functions-and-ans)
- [Commands, functions and aliases](#commands-functions-and-aliases)
- [Commands come from mod files](#commands-come-from-mod-files)
- [Meta commands](#meta-commands)
- [Errors and interruption](#errors-and-interruption)
- [Line editing and history](#line-editing-and-history)
- [Limitations](#limitations)
<!-- /toc -->

## Start it

From an installed package or a source checkout:

```sh
ezmath repl
# or
easy-math-lang repl
# from a source checkout
uv run ezmath repl
```

Options:

```text
--mode MODE     start in auto (default), numeric, symbolic, exact or float
--no-prompt     do not print the >>> / ... prompts
--no-history    do not read or write the history file
```

You can pass files after the options: `.ezmath` files run their lines,
`.toml` files add commands as mods (see [Command mods](mods.md)).

## The same syntax as everywhere else

The REPL does not define a second dialect. It reuses the compiler's
front end:

- `^` is a power, `*pi` is pi, and `*sin(x)` is the same command as in a
  document (see [Writing math](algebra.md)).
- `*command(...)` names, aliases and argument counts come from the same
  command table as the compiler (`commands.toml` plus your mods).
- `<name>` variables and `//` comments behave like they do in a file.
- `pi`, `e`, `sin`, `cos`, `tan`, `sqrt`, `log` (base 10), `ln`, `abs`
  and `exp` are the shared math functions from the compiler's whitelist.

A line can span several lines when a bracket is still open; the prompt
changes from `>>> ` to `... ` until you close it.

```text
>>> *frac(1 +
... 1 ; 4)
1/2
```

### Implicit multiplication

Adjacent factors are joined with an implicit `*`:

| You type | It means | Why |
|---|---|---|
| `2x`, `2pi`, `2sin(x)` | `2*x`, `2*pi`, `2*sin(x)` | a number before a name |
| `3(x + 1)` | `3*(x + 1)` | a number before `(` |
| `(a + b)(c + d)` | `(a + b)*(c + d)` | `)` before `(` |
| `(x + 1)2` | `(x + 1)*2` | `)` before a number |
| `(x + 1)sin(x)` | `(x + 1)*sin(x)` | `)` before a name |

A name directly before `(` is a **call** when it is a known function,
command or user-defined function, and a **product** only when it is a
defined variable:

```text
>>> x = 5
>>> x(2)
10
>>> foo(3)
NameError: name 'foo' is not defined
```

Multi-letter names are never split: `xy` is one name (and `sinx` is not
`sin*x`). Two numbers or two names side by side are still a syntax error
(`2 3`, `x y`); write `2*3` or `x*y`. Scientific notation stays one
number: `2e3` is `2000`, not `2*e*3`.

### Separators

Plain calls accept both `,` and `;` between arguments:

```text
>>> solve(x^2 = 4, x)
x = -2, x = 2
>>> solve(x^2 = 4; x)
x = -2, x = 2
>>> limit(sin(x)/x; x; 0)
1
```

The same holds for `*diff`, `*int` and the other commands that take
ordinary arguments: `*diff(x^3, x)` and `*diff(x^3; x)` are the same.
Where a command gives `;` a meaning of its own, that meaning is kept:
`*matrix(1; 2 | 3; 4)` still uses `|` for rows and `;` for cells, and
`*set(x; x > 0)` is still a set builder. A `;` with no space after it is
an argument separator, not a thousands comma: `max(1;234)` is `234`.

## Numeric and symbolic modes

`auto` is the default:

- a purely numeric expression is evaluated with the **NumPy** backend;
- an expression with free symbols, or a symbolic command, uses the
  **SymPy** backend.

Switch explicitly with `:mode numeric` or `:mode symbolic`; `:mode auto`
goes back. `:mode` alone prints the current mode.

### Exact and float numbers

Numbers are **exact** by default: integer and rational arithmetic stays a
fraction instead of becoming a binary float.

```text
>>> 1/2
1/2
>>> 1/3 + 1/6
1/2
>>> 6/3
2
>>> 0.5 + 1/3
5/6
```

Decimal literals are exact rationals in exact mode (`0.1` is `1/10`), so
`1/3 + 0.1` is `13/30`. Results that cannot be rational - `sqrt(2)`,
`pi`, `e`, `sin(1)` - fall back to a decimal, while perfect roots stay
exact (`sqrt(9)` is `3`, `sqrt(1/4)` is `1/2`). Powers with integer
exponents stay exact too, including negative ones (`(2/3)^2` is `4/9`,
`2^-3` is `1/8`).

`:mode float` restores the old decimal behavior and `:mode exact`
switches back. `:mode` alone prints both the backend mode and the number
mode:

```text
>>> :mode
Mode: auto (numbers: exact)
>>> :mode float
Mode: auto (numbers: float)
```

The choice lasts for the session; `:reset` returns to the defaults.
With the SymPy backend, exact rationals use `sympy.Rational`, and an
irrational result keeps its symbolic form plus an approximation, for
example `sqrt(2) ≈ 1.41421356237`.

`:frac` toggles an optional decimal hint after fraction results
(`1/3  ≈ 0.333333333333`); it is off by default. Very large exponents are
refused with a clear error instead of hanging the console
(`2^(10^9)` reports "exponent too large").

The numeric backend covers vectors, column vectors (`*vec`), matrices
(`*matrix`, `*det`), trigonometry, logarithms, roots, sums and products.
`@` is matrix multiplication, while `*` is element-wise.

```text
>>> *vec(1; 2; 3) + *vec(4; 5; 6)
[[5],
 [7],
 [9]]
>>> *matrix(1; 2 | 3; 4) @ *matrix(5; 6 | 7; 8)
[[19, 22],
 [43, 50]]
```

The symbolic backend provides `diff`, `integrate`, `solve`, `simplify`,
`expand`, `factor` and `limit`:

```text
>>> diff(x^3, x)
3*x^2
>>> solve(x^2 = 4, x)
x = -2, x = 2
>>> simplify((x^2 - 1)/(x - 1))
x + 1
```

### How results are printed

- Powers use the ezmath spelling: `3*x^2`, never `3*x**2`.
- `solve` names the variable: `x = 2, x = 3`, or `x = (no solution)`.
- Irrational symbolic numbers add a decimal approximation when the two
  differ: `sqrt(2) ≈ 1.41421356237`. Exact rationals print alone in exact
  mode (`1/2`); `:frac` adds their approximation back.
- Float results are rounded to about 12 significant digits, so in float
  mode `0.1 + 0.2` prints `0.3` instead of `0.30000000000000004`.
- Column vectors and matrices stay aligned grids:

  ```text
  >>> *vec(1; 20; 3)
  [ 1]
  [20]
  [ 3]
  ```

- When an operation has no closed form, the result says so:
  `Integral(x^x, x) (no closed form found; returned unevaluated)`.

### The symbolic extra

SymPy is optional and never imported unless a symbolic operation runs.
How you get it depends on the install:

- **pip / uv**: `pip install "easy-math-lang[symbolic]"` (or
  `uv sync --extra symbolic`).
- **Windows installer**: tick **Symbolic engine (SymPy)** in the
  installer's component list. It is unticked by default and adds about
  17 MB on disk; it is installed as `symbolic\` beside the CLI binary.
- **Frozen builds** (portable installs, Linux packages, macOS): the
  engine is a self-contained `symbolic/` directory (SymPy, mpmath and a
  `manifest.json`). Build one with
  `uv run --extra symbolic python scripts/build_symbolic_addon.py`.
  The REPL looks for it in this order:
  1. `EASYMATH_SYMBOLIC_PATH` (the add-on directory; useful for portable
     installs),
  2. `<directory of the executable>/symbolic`,
  3. the platform location, such as `/usr/lib/easy-math-lang/symbolic`
     on Linux, `Contents/Resources/symbolic` in a macOS app, or the
     Program Files install directory on Windows.

  The manifest is checked before anything is imported: the add-on
  format, the Python minor version and the easy-math-lang version must
  match. A stale or mismatched add-on is reported with the exact
  mismatch instead of being loaded.

Without the engine, everything numeric still works; symbolic commands
print a message telling you how to install it for your install type.

### Installing SymPy automatically (source runs)

When you run from a source checkout (`uv run`, `pip install -e`,
`python -m ...`), the first symbolic operation checks whether SymPy is
importable. If it is missing and the terminal is interactive, the REPL
asks once:

```text
SymPy is needed for symbolic mode. Install it now? [Y/n]
```

Yes (or Enter) installs the pinned versions with the current
interpreter, using `python -m pip install sympy==1.14.0 mpmath==1.3.0`
when pip is available and
`uv pip install --python "<python>" sympy==1.14.0 mpmath==1.3.0`
otherwise. The newly installed engine is imported immediately - no
restart needed.

The prompt accepts Enter/`y`/`yes` as yes and `n`/`no` as no; anything
else asks again. Ctrl-C or Ctrl-D (Ctrl-Z then Enter on Windows) cancels
only the current command: the REPL prints `Cancelled.` and asks again
next time. An explicit `no` is remembered for the session; the next
symbolic attempt says so and suggests `:install-symbolic`, which forgets
that answer and asks again.

When SymPy cannot be loaded or installed, the error prints both manual
commands, for example:

```text
uv pip install --python "<python>" sympy==1.14.0 mpmath==1.3.0
or: "<python>" -m pip install sympy==1.14.0 mpmath==1.3.0
```

The `uv` form works in a venv without pip; the `-m pip` form works
wherever pip is installed.

Non-interactive runs (no TTY, CI) and `EZMATH_AUTO_INSTALL=0` never
prompt or install; they print the command instead. Set
`EZMATH_AUTO_INSTALL=1` to install without asking. Frozen builds (the
installers and portable builds) never run pip: they use the `symbolic/`
add-on described above, so re-run the installer and tick
**Symbolic engine (SymPy)** when it is missing.

## Variables, functions and ans

```text
>>> a = 5
>>> a * 2
10
>>> f(x) = x^2 + 1
>>> f(3)
10
>>> ans + 1
11
```

`ans` always holds the previous result. `:vars` lists the variables and
functions in the session; `:reset` forgets them (and `ans`).

## Commands, functions and aliases

Every symbolic operation works in both spellings - a plain call and a
`*command` - and the short aliases below are accepted too. `:help <name>`
shows the details of any one of them.

| Operation | Plain call | Command | Aliases |
|---|---|---|---|
| derivative | `diff(f, x)` | `*diff(f; x)` | `derivative`, `*derivative` |
| partial derivative | - | `*pdiff(f; x)` | |
| integral | `integrate(f, x)` | `*int(f; x)` | `int`, `integral`, `*integral`, `*integrate` |
| solve | `solve(eq, x)` | `*solve(eq; x)` | |
| simplify | `simplify(expr)` | `*simplify(expr)` | |
| expand | `expand(expr)` | `*expand(expr)` | |
| factor | `factor(expr)` | `*factor(expr)` | |
| limit | `limit(f, x, a)` | `*lim(x -> a; f)` | `lim`, `*limit` |
| sum | `summation('k=1', n, body)` | `*sum(k=1; n; body)` | `*summation` |
| product | `product('k=1', n, body)` | `*prod(k=1; n; body)` | `*product` |
| vector | `vec(1, 2, 3)` | `*vec(1; 2; 3)` | |
| matrix | `matrix('1; 2 \| 3; 4')` | `*matrix(1; 2 \| 3; 4)` | `*mat` |
| determinant | `det('1; 2 \| 3; 4')` | `*det(1; 2 \| 3; 4)` | |
| set | `set_literal('1; 2; 3')` | `*set(1; 2; 3)` | |

`*lim` takes the arrow form `*lim(x -> 0; sin(x)/x)`; the plain call uses
`limit(expr, x, value)`.

## Commands come from mod files

A mod command is evaluable only when its mod entry has an `eval` rule.
The built-in table ships rules for the calculator commands (`*frac`,
`*sqrt`, `*pow`, `*sum`, `*int`, `*diff`, `*vec`, `*matrix`, ...), and the
REPL adds eval-only spellings such as `*solve` and `*expand` without a
registry entry.
Display-only commands such as `*hat(x)` report "not evaluable" with a
hint instead of crashing - try `:tex *hat(x)` to see their Typst output.

User mods may add an `eval` template too:

```toml
[[commands]]
name = "double"
args = 1
typst = "$2 ({0})$"
eval = "2 * ({0})"
```

Then `*double(21)` is `42` in the REPL. Templates use `{0}`, `{1}`, ...
for arguments, `{*}` for all arguments, `{inner}` for the raw text inside
the parentheses, and an optional `!r` suffix to pass a value as a string.
Only whitelisted math functions can be called; mods still cannot run
arbitrary code.

## Meta commands

| Command | What it does |
|---|---|
| `:help [name]` | List commands and functions by group, or show details for one name |
| `:vars` | List variables and functions |
| `:clear` | Clear the screen |
| `:reset` | Forget variables, functions and `ans` |
| `:tex <expr>` | Show the Typst the compiler would generate |
| `:load <file>` | Run a `.ezmath` file or load a `.toml` mod |
| `:mode exact\|float\|numeric\|symbolic\|auto` | Change the number mode or the evaluation backend |
| `:frac` | Toggle decimal hints after fraction results |
| `:install-symbolic` | Forget a declined install and ask again |
| `:quit` | Leave (Ctrl-D also works) |

## Errors and interruption

A bad line never ends the session. Errors use the compiler's Python-style
diagnostic block, with `<repl>` as the file name:

```text
>>> 1 / 0
[Error] Line 1: ZeroDivisionError: division by zero
  File "<repl>", line 1, column 5
    1 / 0
        ^
```

Where possible, raw Python messages are rewritten in ezmath terms:
`2 3` becomes "missing operator, did you mean 2*3?", `1 + * 2` reports two
operators in a row, and `2..3` suggests `2.3`. The caret points at the
token you typed, even when the error came from inside `*command(...)`.

Ctrl-C cancels the line you are typing, or interrupts a running
evaluation, and returns you to the prompt. A long symbolic computation
such as `expand((x + y + z + w)^35)` stops promptly; variables, functions
and `ans` keep their previous values. Ctrl-D (end of input) exits.

## Line editing and history

When `prompt_toolkit` is installed (`pip install easy-math-lang[repl]`)
the REPL gets arrow-key history, completion for command names and meta
commands, and light syntax highlighting. Otherwise it falls back to the
standard `input()` line editor (readline where the platform has it) or
plain input. History is stored in `~/.config/ezmath/repl_history`.

## Limitations

- Results are text, not typeset math; use `:tex` or compile a document
  for the final PDF.
- Exactness applies to scalar results. Vector and matrix cells are
  stored as floats, so a fraction inside `*vec` or `*matrix` is shown
  as a decimal.
- `*draw(...)` blocks and other document-only constructs are not
  evaluated.
- Symbolic simplification is SymPy's: a result may be correct but not
  the shortest form.
