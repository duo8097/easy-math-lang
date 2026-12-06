"""Internal implementation of the document pipeline helpers.

The public import path stays ``compiler.pipeline``; this package holds
the pure per-line phases so the public module can stay focused on the
compile loop, export and CLI. See ``compiler/pipeline.py``.
"""
