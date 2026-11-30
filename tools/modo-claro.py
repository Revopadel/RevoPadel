# Uso: python3 tools/modo-claro.py real/index.html  (vuelve a generar el modo claro tras cambiar estilos)
# Genera las reglas del modo claro a partir del CSS oscuro de la app
import re,sys
p=sys.argv[1];s=open(p).read()
START='/* ===== MODO CLARO (generado) ===== */'
if START in s:
    a=s.index(START);b=s.index('/* ===== FIN MODO CLARO ===== */')+len('/* ===== FIN MODO CLARO ===== */')
    s=s[:a]+s[b:]
st=s.index('<style>')+7;en=s.rindex('</style>')
css=s[st:en]
css_nc=re.sub(r'/\*.*?\*/','',css,flags=re.S)
# quitar @keyframes completos
def strip_blocks(c,kw):
    out='';i=0
    while True:
        j=c.find(kw,i)
        if j<0:out+=c[i:];break
        out+=c[i:j];k=c.index('{',j);depth=1;k+=1
        while depth:
            if c[k]=='{':depth+=1
            elif c[k]=='}':depth-=1
            k+=1
        i=k
    return out
css_nc=strip_blocks(css_nc,'@keyframes')
# aplanar @media: tomamos su contenido con el prefijo de la media
rules=[]
def parse(c,media=None):
    i=0
    while i<len(c):
        j=c.find('{',i)
        if j<0:break
        sel=c[i:j].strip()
        if sel.startswith('@media') or sel.startswith('@supports'):
            k=j+1;depth=1
            while depth:
                if c[k]=='{':depth+=1
                elif c[k]=='}':depth-=1
                k+=1
            parse(c[j+1:k-1],sel);i=k;continue
        if sel.startswith('@'):
            k=c.index('}',j);i=k+1;continue
        k=c.index('}',j)
        rules.append((media,sel,c[j+1:k]));i=k+1
parse(css_nc)
def rgb(h):
    h=h.lstrip('#')
    if len(h)==3:h=''.join(x*2 for x in h)
    return [int(h[i:i+2],16) for i in (0,2,4)]
def inv(h):
    r,g,b=rgb(h);mx=max(r,g,b)
    if (r+g+b)/3>60:return None
    t=lambda c:max(0,min(255,round(247+(c-mx)*0.6)))
    return '#%02X%02X%02X'%(t(r),t(g),t(b))
def lighttext(h):
    r,g,b=rgb(h)
    return (r+g+b)/3>170 and max(r,g,b)-min(r,g,b)<40
SKIP=('.cv','.btn-story','.auth-court','.splash-bar','.cv-')
VARMAP={'--bg':'#F2F3F5','--surface':'#FFFFFF','--surface2':'#ECEEF1','--ink':'#121417','--muted':'#5B626D','--line':'#D9DDE3',
 '--hero':'#FFFFFF','--glass':'rgba(255,255,255,.86)','--glass-line':'rgba(18,20,23,.09)','--hi':'rgba(255,255,255,.9)',
 '--ok':'#15803D','--warn':'#B45309','--bad':'#DC2626','--accent':'#2F5BD3'}
out=[]
for media,sel,body in rules:
    if any(x in sel for x in SKIP):continue
    decls=[d.strip() for d in body.split(';') if d.strip()]
    new=[]
    for d in decls:
        if ':' not in d:continue
        prop,val=d.split(':',1);prop=prop.strip();val=val.strip()
        if sel.strip()==':root' or sel.strip().startswith(':root'):
            if prop in VARMAP:new.append(f'{prop}:{VARMAP[prop]}')
            if prop=='color-scheme':new.append('color-scheme:light')
            continue
        v2=val
        v2=re.sub(r'rgba\(\s*255\s*,\s*255\s*,\s*255\s*,\s*([0-9.]+)\s*\)',lambda m:'RGBAW(%s)'%(round(min(1,float(m.group(1))*0.85),3)),v2)
        v2=re.sub(r'rgba\(\s*0\s*,\s*0\s*,\s*0\s*,\s*([0-9.]+)\s*\)',lambda m:'rgba(18,20,23,%s)'%(round(float(m.group(1))*0.22,3)),v2)
        isbg=prop.startswith('background')
        def darkrgba(m):
            r,g,b,a=int(m.group(1)),int(m.group(2)),int(m.group(3)),m.group(4)
            if r==0 and g==0 and b==0:return m.group(0)
            if max(r,g,b)<60:
                return ('rgba(242,243,245,%s)'%a) if isbg else ('rgba(18,20,23,%s)'%round(float(a)*0.22,3))
            return m.group(0)
        v2=re.sub(r'rgba\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*,\s*([0-9.]+)\s*\)',darkrgba,v2)
        v2=re.sub(r'#[0-9A-Fa-f]{6}\b|#[0-9A-Fa-f]{3}\b',lambda m:(inv(m.group(0)) or m.group(0)),v2)
        v2=re.sub(r'RGBAW\(([0-9.]+)\)',lambda m:'rgba(18,20,23,%s)'%m.group(1),v2)
        if prop=='color':
            mm=re.fullmatch(r'(#[0-9A-Fa-f]{6}|#[0-9A-Fa-f]{3})\s*(!important)?',val.strip())
            if mm and lighttext(mm.group(1)):v2='#3B414B'+(' !important' if mm.group(2) else '')
        if prop=='color' and re.fullmatch(r'var\(--lime\)\s*(!important)?',val):v2='#557000'+(' !important' if 'important' in val else '')
        if prop in('color','fill') and re.fullmatch(r'#(fff|FFF|ffffff|FFFFFF|EEF2F7|eef2f7)\s*(!important)?',val):v2='var(--ink)'
        if v2!=val:new.append(f'{prop}:{v2}')
    if not new:continue
    sels=[]
    for x in sel.split(','):
        x=x.strip()
        if x in(':root','html'):sels.append('html[data-theme="light"]')
        elif x.startswith('html '):sels.append('html[data-theme="light"] '+x[5:])
        elif x.startswith('body'):sels.append('html[data-theme="light"] '+x)
        else:sels.append('html[data-theme="light"] '+x)
    rule=','.join(sels)+'{'+';'.join(new)+'}'
    out.append(f'{media}{{{rule}}}' if media else rule)
extra='''
html[data-theme="light"] .splash-logo,html[data-theme="light"] .loader .splash-logo,html[data-theme="light"] .top svg{color:#121417}
html[data-theme="light"] .auth-h span,html[data-theme="light"] .pc-lvl b,html[data-theme="light"] .rkme-pos,html[data-theme="light"] .resbox.win .resh,html[data-theme="light"] .pc-sub,html[data-theme="light"] .auth-switch .linkbtn,html[data-theme="light"] .af-ic,html[data-theme="light"] .pc-club.rank{color:#557000}
html[data-theme="light"] .seg{background:#E4E7EB;border-color:transparent}
html[data-theme="light"] .seg button.on{background:#FFFFFF;color:var(--ink);box-shadow:0 2px 8px -3px rgba(18,20,23,.28)}
html[data-theme="light"] .logo circle,html[data-theme="light"] .splash-logo circle{stroke:#9CB51E;stroke-width:6}
html[data-theme="light"] .slot.free small,html[data-theme="light"] .slot.taken.watched small{color:#3F5500}
'''
block=START+'\n'+'\n'.join(out)+extra+'/* ===== FIN MODO CLARO ===== */\n'
s=s[:en]+block+s[en:] if False else s
st=s.index('<style>')+7;en=s.rindex('</style>')
s=s[:en]+block+s[en:]
open(p,'w').write(s)
print(len(out),'reglas')
