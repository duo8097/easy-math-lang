"""Small helpers shared by the compiler, LSP and editor.

These modules are deliberately dependency-free so they can be imported
by every front end (including the frozen binaries) without pulling in Qt
or the Typst toolchain.
"""
