"""start.py <helper|server|watch|address|buttons|send> [what]: runs that part of AgOpenOS.

Python compiles a file it is started with every time anew, and keeps only what is imported. So the parts
are imported from here, already compiled when the image is built: a slow tablet starts sooner.
"""
import importlib
import sys

if __name__ == "__main__":
    del sys.argv[0]
    importlib.import_module(sys.argv[0]).main()
