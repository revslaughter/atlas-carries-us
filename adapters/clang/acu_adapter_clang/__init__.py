"""The Clang adapter of Atlas Carries Us, which reads C++.

It parses C++ code with libclang, never builds or runs it, and writes the
data format of docs/schema.md. See docs/adapters/clang.md for the decisions
and the limits.
"""
