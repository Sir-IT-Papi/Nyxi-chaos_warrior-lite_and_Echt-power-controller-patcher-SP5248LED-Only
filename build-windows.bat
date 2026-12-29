@echo off
rem Build a portable single-file Windows program: dist\NYXI_Chaos_Tool.exe (needs Python 3.9+ from python.org).
py -m pip install --upgrade pyinstaller sv-ttk pillow
py -m PyInstaller --noconfirm --onefile --windowed --name NYXI_Chaos_Tool --icon nyxitool/icon.png --collect-data sv_ttk --collect-submodules nyxitool --hidden-import argparse --hidden-import base64 --hidden-import datetime --hidden-import hashlib --hidden-import importlib.util --hidden-import runpy --hidden-import ctypes.wintypes --uac-admin --add-data "nyxitool/helpers;nyxitool/helpers" --add-data "nyxitool/icon.png;nyxitool" nyxi-tool.py
echo Built dist\NYXI_Chaos_Tool.exe
