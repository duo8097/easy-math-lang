# Examples

Every `.ezmath` file below was compiled successfully with the project
compiler. Start near the top, then move down when you want more features in
one document. A PDF in the Result column is the saved output of the `.ezmath`
file beside it.

| File | What it teaches | Difficulty | Result |
| --- | --- | --- | --- |
| [example.ezmath](example.ezmath) | Start here: one garden-rectangle problem, step by step — names, `calc()`, fractions, roots, sums and symbols in order. | Start here (beginner) | [example.pdf](example.pdf) |
| [construction_points.ezmath](construction_points.ezmath) | Builds a triangle's orthocenter step by step from two altitude feet. | Intermediate | — |
| [draw_test.ezmath](draw_test.ezmath) | Four figures made from rules instead of coordinates: a right triangle, an isosceles triangle, a tangent circle, and equal angles. | Intermediate | [draw_test.pdf](draw_test.pdf) |
| [example_4.ezmath](example_4.ezmath) | Integrals, equation systems, vectors, binomials and the extra trig names, each in a short problem. | Intermediate | [example_4.pdf](example_4.pdf) |
| [example_2.ezmath](example_2.ezmath) | A written proof about ratios inside a triangle, with its figure built from rules. | Advanced | [example_2.pdf](example_2.pdf) |
| [example_6.ezmath](example_6.ezmath) | Text styling, number sets, derivatives, determinants, aligned equations, and the `sine.png` image. | Advanced | [example_6.pdf](example_6.pdf) |
| [example_5.ezmath](example_5.ezmath) | A practice page: one mini-problem per idea, combining nearly every everyday feature. | Advanced | [example_5.pdf](example_5.pdf) |
| [example_3.ezmath](example_3.ezmath) | The full syntax tour in numbered sections: symbols, tables, plots, document structure and drawing. | Advanced | [example_3.pdf](example_3.pdf) |

Note: [sine.png](sine.png) is an image asset used by [example_6.ezmath](example_6.ezmath).

To compile an example from the repository root, replace the file name below
with any `.ezmath` file from the table:

```sh
uv run easy-math-lang examples/construction_points.ezmath
```
