"""FFXI's own settings for a launcher that has no Windows desktop: sound, picture details and the controller.

The game reads them from its registry branch. They are written once for each change made in the launcher, so a
later change with the game's own configuration tool stays until the launcher's settings change again.
"""
import hashlib
import json
from pathlib import Path
import re

BRANCHES={'US':r'PlayOnlineUS\SquareEnix','EU':r'PlayOnlineEU\SquareEnix','JP':r'PlayOnline\Square'}
# Window size and mode belong to the display profile, which client-launch.exe applies and can undo.
NUMBERS={'0000','0007','0011','0017','0018','0019','0021','0022','0023','0028','0029','0035','0036','0037','0038','0040'}
TEXTS={'padmode000':r'(?:[01],){5}[01]','padsin000':r'(?:-?\d{1,2},){26}-?\d{1,2}'}


def validate(settings):
    if not isinstance(settings,dict) or not settings:raise ValueError('Unsupported game settings')
    for name,value in settings.items():
        if name in NUMBERS:
            if type(value) is not int or not 0<=value<=16384:raise ValueError('Unsupported value for game setting '+name)
        elif name not in TEXTS or not isinstance(value,str) or not re.fullmatch(TEXTS[name],value):
            raise ValueError('Unsupported game setting')
    return settings


def registry_file(region,settings):
    lines=['REGEDIT4','','[HKEY_LOCAL_MACHINE\\Software\\WOW6432Node\\'+BRANCHES[region]+'\\FinalFantasyXI]']
    for name in sorted(settings):
        value=settings[name]
        lines.append('"'+name+'"='+('dword:%08x'%value if isinstance(value,int) else '"'+value+'"'))
    return '\r\n'.join(lines)+'\r\n\r\n'


def apply(supervisor,region,prefix=Path('/prefix'),session=Path('/session')):
    settings=validate(supervisor.req['game_settings']);text=registry_file(region,settings)
    receipt=prefix/'lsb-game-settings.json';digest=hashlib.sha256(text.encode('ascii')).hexdigest()
    try:known=json.loads(receipt.read_text()).get('sha256')
    except (OSError,ValueError,AttributeError):known=None
    if known!=digest:
        file=session/'game-settings.reg';file.write_bytes(text.encode('ascii'))
        supervisor.wine(['regedit','/S','Z:'+str(file).replace('/','\\')],90,'Game settings')
        receipt.write_text(json.dumps(dict(sha256=digest,settings=settings)))
    supervisor.status(game_settings='unchanged' if known==digest else 'applied')
