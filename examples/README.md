# Examples

Start at level 1 and work up: each file opens with a short note on
what it teaches and what to look at in its PDF. Every `.ezmath`
file has a matching PDF beside it, compiled with the project
compiler.

## Level 1 — Beginner

| File | What it teaches | PDF |
| --- | --- | --- |
| [01-hello-math.ezmath](01-beginner/01-hello-math.ezmath) | Plain text, headings and lists, naming numbers, `calc(...)`, and a first piece of inline math. | [01-hello-math.pdf](01-beginner/01-hello-math.pdf) |
| [02-fractions-powers-and-roots.ezmath](01-beginner/02-fractions-powers-and-roots.ezmath) | Fractions, powers, roots, absolute value, subscripts, and commands inside commands — with the garden diagonal. | [02-fractions-powers-and-roots.pdf](01-beginner/02-fractions-powers-and-roots.pdf) |
| [03-symbols-in-everyday-math.ezmath](01-beginner/03-symbols-in-everyday-math.ezmath) | Keyboard shortcuts (`<=`, `->`, …), Greek letters, constants, degrees, and shape words in running text. | [03-symbols-in-everyday-math.pdf](01-beginner/03-symbols-in-everyday-math.pdf) |
| [04-solving-an-equation.ezmath](01-beginner/04-solving-an-equation.ezmath) | Staged calculations, `*define` versus calculated variables, grouped variables, and literal text with `*p(...)`. | [04-solving-an-equation.pdf](01-beginner/04-solving-an-equation.pdf) |

## Level 2 — Intermediate

| File | What it teaches | PDF |
| --- | --- | --- |
| [01-functions-and-trig.ezmath](02-intermediate/01-functions-and-trig.ezmath) | Functions with one argument, every trig name, inverse and hyperbolic names, and logarithms. | [01-functions-and-trig.pdf](02-intermediate/01-functions-and-trig.pdf) |
| [02-limits-sums-and-integrals.ezmath](02-intermediate/02-limits-sums-and-integrals.ezmath) | Sums, products, limits, integrals (indefinite, definite, contour), and derivatives. | [02-limits-sums-and-integrals.pdf](02-intermediate/02-limits-sums-and-integrals.pdf) |
| [03-matrices-vectors-and-cases.ezmath](02-intermediate/03-matrices-vectors-and-cases.ezmath) | Vectors, matrices, determinants, equation systems and piecewise functions with `*cases`, aligned equations, and binomials. | [03-matrices-vectors-and-cases.pdf](02-intermediate/03-matrices-vectors-and-cases.pdf) |
| [04-text-styling-sets-and-accents.ezmath](02-intermediate/04-text-styling-sets-and-accents.ezmath) | Bold, italic and underline styling, number sets, set notation, accents over letters, and spacing words. | [04-text-styling-sets-and-accents.pdf](02-intermediate/04-text-styling-sets-and-accents.pdf) |
| [05-first-draw-a-triangle.ezmath](02-intermediate/05-first-draw-a-triangle.ezmath) | A first `*draw` figure: pinned coordinates, a labeled triangle, one measured angle, and an arc of a circle. | [05-first-draw-a-triangle.pdf](02-intermediate/05-first-draw-a-triangle.pdf) |

## Level 3 — Advanced

| File | What it teaches | PDF |
| --- | --- | --- |
| [01-constrained-draw.ezmath](03-advanced/01-constrained-draw.ezmath) | Figures from rules instead of coordinates: a right triangle, an isosceles triangle, a tangent circle, and equal angles. | [01-constrained-draw.pdf](03-advanced/01-constrained-draw.pdf) |
| [02-construction-points.ezmath](03-advanced/02-construction-points.ezmath) | Points built from other points: midpoint, centroid, altitude feet, orthocenter, and circumcenter. | [02-construction-points.pdf](03-advanced/02-construction-points.pdf) |
| [03-tables-plots-and-pages.ezmath](03-advanced/03-tables-plots-and-pages.ezmath) | Tables, function plots, document title and font, Typst-style headings, and a page break. | [03-tables-plots-and-pages.pdf](03-advanced/03-tables-plots-and-pages.pdf) |
| [04-proof-with-a-figure.ezmath](03-advanced/04-proof-with-a-figure.ezmath) | A short written proof about ratios inside a triangle, with its figure built from intersection rules. | [04-proof-with-a-figure.pdf](03-advanced/04-proof-with-a-figure.pdf) |
| [05-picture-and-symbol-reference.ezmath](03-advanced/05-picture-and-symbol-reference.ezmath) | An image in a document, and a reference page of the less common symbol keywords. | [05-picture-and-symbol-reference.pdf](03-advanced/05-picture-and-symbol-reference.pdf) |

Asset: [daytime-temperature.png](03-advanced/daytime-temperature.png)
is the chart used by
[05-picture-and-symbol-reference.ezmath](03-advanced/05-picture-and-symbol-reference.ezmath);
it lives beside that file, and the `*image(...)` path is relative
to it.

To compile any example from the repository root:

```sh
uv run easy-math-lang examples/01-beginner/01-hello-math.ezmath
```
