"""Runs the Clang adapter from its folder: `python3 <folder>`.

A release ships this file and the package `acu_adapter_clang` as the folder
`acu-adapter-clang/`, and acu runs that folder with Python. Python then puts
the folder, never the working folder, first on its module path. The adapter
takes no zip application, because libclang reads the headers in
`acu_adapter_clang/stubs` from the disk.
"""

import sys

from acu_adapter_clang.__main__ import main

#: Runs the adapter when Python runs this folder.
if __name__ == "__main__":
    sys.exit(main())
