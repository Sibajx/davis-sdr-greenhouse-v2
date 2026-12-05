import re,sys
from datetime import datetime as D
L=[l for l in open(sys.argv[1],encoding='utf-8',errors='replace') if l[:10]>='2026-11-07' and l[:10]<='2026-11-16']
ts=lambda l:D.strptime(l[:23],'%Y-%m-%d %H:%M:%S,%f')
eps=[];cur=None
for l in L:
    if 'Watchdog: reiniciando' in l or ('[ERROR] SDR' in l and cur is None):
        if cur is None: cur={'t':ts(l),'tipo':'wd' if 'Watchdog' in l else 'usb'}
    elif 'rtldavis iniciado' in l and cur is not None and 'ini' not in cur:
        cur['ini']=ts(l)
    elif 'sincronizado' in l and cur is not None:
        cur['sync']=ts(l); eps.append(cur); cur=None
for tipo in ['wd','usb',None]:
    e=[x for x in eps if tipo is None or x['tipo']==tipo]
    a=[(x['ini']-x['t']).total_seconds() for x in e]; b=[(x['sync']-x['t']).total_seconds() for x in e]
    print(tipo or 'todos',len(e),'falla->reinicio %.2f s'%(sum(a)/len(a)),'falla->1er paquete %.1f s (mediana %.1f, max %.1f)'%(sum(b)/len(b),sorted(b)[len(b)//2],max(b)))
for x in eps: print(x['tipo'],x['t'],(x['ini']-x['t']).total_seconds(),(x['sync']-x['t']).total_seconds())
