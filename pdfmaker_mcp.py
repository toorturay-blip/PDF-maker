#!/usr/bin/env python3
"""PDF Maker MCP server (stdio). Same server as `PDFMaker.exe --mcp`.

Claude Code:  claude mcp add pdfmaker -- python pdfmaker_mcp.py
(or point it at PDFMaker.exe with --mcp). See README "MCP server".
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pdfmaker import run_mcp

if __name__ == "__main__":
    raise SystemExit(run_mcp())
