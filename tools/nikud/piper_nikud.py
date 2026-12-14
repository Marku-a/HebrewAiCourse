import json,re,sys,unicodedata
sys.path.insert(0,'tools/nikud')
src=open('tools/nikud/fixniq.py',encoding='utf-8').read()
src=src[:src.index('for k,v in N.items()')].replace("N=json.load(open('tools/narration_he.json',encoding='utf-8'))","")
exec(src)
from dicta_onnx import Dicta
from phonikud_onnx import Phonikud
from phonikud import phonemize
D=Dicta('/tmp/claude-0/sp/models/dicta-1.0.onnx'); P=Phonikud('/tmp/claude-0/sp/models/phonikud-1.0.int8.onnx')
L=json.load(open('/tmp/claude-0/sp/lines.json'))
N=json.load(open('tools/narration_he.json',encoding='utf-8'))
LET=re.compile('[א-ת]'); MK=re.compile('[֑-ׇ|]')
def letters(w): return ''.join(c for c in w if not MK.match(c))
def split_letters(w):
    out=[];  # list of [prefix_nonletter, letter, marks]
    cur=None
    for c in w:
        if LET.match(c): cur=[c,'']; out.append(cur)
        elif MK.match(c) and cur is not None: cur[1]+=c
        else: out.append([c,''])
    return out
def merge(dw,pw):
    if letters(dw)!=letters(pw): return None
    ds,ps=split_letters(dw),split_letters(pw)
    if len(ds)!=len(ps): return None
    r=''
    for (c,dm),(_,pm) in zip(ds,ps):
        extra=('ֽ' if 'ֽ' in pm and 'ְ' in dm else '')+('֫' if '֫' in pm else '')
        r+=c+dm+extra
    return r
miss=0; tot=0
for l in L:
    t=l['text']
    d=U(t); d=U(D.add_diacritics(t)); d=U(rules(d))
    for a_,b_ in FIX: d=d.replace(U(a_),U(b_))
    d=re.sub(U('רִת[ָּ]*מָה'),U('רִתְמָה'),d)
    p=P.add_diacritics(t).replace('|','')
    dws,pws=d.split(),p.split()
    if len(dws)!=len(pws): res=d; miss+=len(dws)
    else:
        out=[]
        for dw,pw in zip(dws,pws):
            tot+=1; m=merge(dw,pw)
            if m is None: miss+=1; out.append(dw)
            else: out.append(m)
        res=' '.join(out)
    N.setdefault(l['key'],{'text':t})['piper']=res
print('words',tot,'unmerged',miss)
json.dump(N,open('tools/narration_he.json','w',encoding='utf-8'),ensure_ascii=False,indent=1)

# ---- phonemes: Dicta vowels, Phonikud stress (same syllable counted from the end) ----
V=re.compile('[aeiou]')
def place(word, idx_from_end):
    w=word.replace('ˈ',''); pos=[m.start() for m in V.finditer(w)]
    if not pos: return w
    i=pos[max(0,len(pos)-idx_from_end)] if idx_from_end<=len(pos) else pos[0]
    j=i
    # stress mark goes before the syllable's onset consonant cluster as phonikud does: before the vowel's preceding consonant? phonikud puts it right before the vowel
    return w[:j]+'ˈ'+w[j:]
def sidx(word):
    i=word.rfind('ˈ')
    return None if i<0 else len(V.findall(word[i:]))
stats=[0,0,0]
for l in L:
    k=l['key']; t=l['text']
    pd=P.add_diacritics(t).split()
    o=phonemize(' '.join(pd)).split()
    n=phonemize(N[k]['piper'].replace('֫','')).split()
    if len(o)!=len(n): N[k]['ph']=' '.join(o); stats[2]+=1; continue
    res=[]
    for a_,b_ in zip(o,n):
        s=sidx(a_)
        if s is None: res.append(b_.replace('ˈ','')); continue
        if re.search(r'(im|ot|ej|ut)[,.:;!?]*$', b_) and len(V.findall(b_))>1: res.append(place(b_,1)); stats[1]+=1  # plural/construct endings: stress on the last syllable
        elif len(V.findall(a_))==len(V.findall(b_)): res.append(place(b_,s)); stats[0]+=1
        else: res.append(place(b_,1)); stats[1]+=1
    if len(pd)==len(res):   # one-letter prefix (be-/le-/ke-) before a consonant: say the e, as a teacher would
        res=[('' if False else (r[0]+'e'+r[1:])) if re.match('^[בכל][\u05b0-\u05bd]*\\|',w) and re.match('^[bkl][^aeiouˈ]',r) else r for w,r in zip(pd,res)]
    N[k]['ph']=' '.join(res)
print('stress copied',stats[0],'ultimate',stats[1],'sentences kept phonikud',stats[2])
json.dump(N,open('tools/narration_he.json','w',encoding='utf-8'),ensure_ascii=False,indent=1)
