"""Use the frozen USB Ask client with the 654 identity and all original checks."""
from pathlib import Path

if __name__=='__main__':
    client=Path(__file__).resolve().parent.with_name('usb_ask_634')/'ask.py'
    source=client.read_text()
    for old,new in [
        ('2026-12-20-ep04-idea-634-usb-ask/BUILD.json','2026-12-20-ep04-idea-654-install-retry/BUILD.json'),
        ('loom-634-usb-ask','loom-654-usb-ask'),
        ('expected normal 634 firmware','expected normal 654 firmware')]:
        if source.count(old)!=1: raise RuntimeError('unexpected USB Ask client')
        source=source.replace(old,new)
    exec(compile(source,str(client),'exec'),{'__file__':str(client),'__name__':'__main__'})
