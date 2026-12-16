# Interactive calculator (REPL)

`ezmath repl` opens a console where you type easy-math-lang expressions
and get results immediately - numeric or symbolic, without writing a
file or building a PDF.

```text
$ ezmath repl
>>> *frac(1 ; 2)
0.5
>>> x = 3
>>> x^2 + 1
10
```

<!-- toc -->
- [Start it](#start-it)
- [The same syntax as everywhere else](#the-same-syntax-as-everywhere-else)
- [Numeric and symbolic modes](#numeric-and-symbolic-modes)
  - [The symbolic extra](#the-symbolic-extra)
- [Variables, functions and ans](#variables-functions-and-ans)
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
--mode MODE     start in auto (default), numeric or symbolic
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
0.5
```

## Numeric and symbolic modes

`auto` is the default:

- a purely numeric expression is evaluated with the **NumPy** backend;
- an expression with free symbols, or a symbolic command, uses the
  **SymPy** backend.

Switch explicitly with `:mode numeric` or `:mode symbolic`; `:mode auto`
goes back. `:mode` alone prints the current mode.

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
3*x**2
>>> solve(x^2 = 4, x)
[-2, 2]
>>> simplify((x^2 - 1)/(x - 1))
x + 1
```

Exact numbers are shown with a decimal approximation when the two
differ, for example `sqrt(2) ≈ 1.41421356237`.

### The symbolic extra

SymPy is optional and never imported unless a symbolic operation runs.
Install it with:

```sh
pip install easy-math-lang[symbolic]
```

Without it, everything numeric still works; symbolic commands print a
message telling you to install the extra.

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

## Commands come from mod files

A command is evaluable only when its mod entry has an `eval` rule. The
built-in table ships rules for the calculator commands (`*frac`,
`*sqrt`, `*pow`, `*sum`, `*int`, `*diff`, `*vec`, `*matrix`, ...).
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
| `:help` | Show the short help text |
| `:vars` | List variables and functions |
| `:clear` | Clear the screen |
| `:reset` | Forget variables, functions and `ans` |
| `:tex <expr>` | Show the Typst the compiler would generate |
| `:load <file>` | Run a `.ezmath` file or load a `.toml` mod |
| `:mode numeric\|symbolic\|auto` | Change the evaluation mode |
| `:quit` | Leave (Ctrl-D also works) |

## Errors and interruption

A bad line never ends the session. Errors use the compiler's Python-style
diagnostic block, with `<repl>` as the file name:

```text
>>> 1 / 0
[Error] Line 1: ZeroDivisionError: division by zero
  File "<repl>", line 1, column 1
    1 / 0
    ^
```

Ctrl-C cancels the line you are typing, or interrupts a running
evaluation, and returns you to the prompt. Ctrl-D (end of input) exits.

## Line editing and history

When `prompt_toolkit` is installed (`pip install easy-math-lang[repl]`)
the REPL gets arrow-key history, completion for command names and meta
commands, and light syntax highlighting. Otherwise it falls back to the
standard `input()` line editor (readline where the platform has it) or
plain input. History is stored in `~/.config/ezmath/repl_history`.

## Limitations

- Results are text, not typeset math; use `:tex` or compile a document
  for the final PDF.
- `*draw(...)` blocks and other document-only constructs are not
  evaluated.
- Symbolic simplification is SymPy's: a result may be correct but not
  the shortest form.
