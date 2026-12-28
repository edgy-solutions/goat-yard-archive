"""Code shared by every lane's pipeline tree.

Nothing here may import from `pipeline/eval/`, `pipeline/reextract/` or
`pipeline/scripts/`: those are the consumers. A shared module that reaches back
into one consumer's tree is not shared, it is that consumer's module with a
longer import path.
"""
