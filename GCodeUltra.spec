# -*- mode: python ; coding: utf-8 -*-
from pathlib import Path
icon='packaging/windows/gcu.ico'
def app(script,name,console):
    a=Analysis([script],pathex=[str(Path('src').resolve())],excludes=['tkinter','PySide6.QtWebEngineCore'])
    z=PYZ(a.pure)
    return EXE(z,a.scripts,[],exclude_binaries=True,name=name,console=console,icon=icon,upx=False),a
cli,c=app('cli_entry.py','gcu',True)
desktop,d=app('desktop.py','GCodeUltra',False)
bundle=COLLECT(cli,desktop,c.binaries,d.binaries,c.datas,d.datas,upx=False,name='GCodeUltra')

