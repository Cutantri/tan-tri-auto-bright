#!/usr/bin/env python3
"""TAN TRI AOV - Zephys 10714 visual layer tool. Requires Python 3 and zstandard or zstd."""
import argparse, copy, io, pathlib, re, struct, subprocess, shutil, uuid, zipfile, xml.etree.ElementTree as ET
BASE=pathlib.Path(__file__).resolve().parent
PREFIX='107_Zhaoyun/skill/'
SKILLS={'S1B1.xml':'01','S2.xml':'02','U1.xml':'03'}
FX='prefab_skill_effects/hero_skill_effects/107_zhaoyun/10714/'
def codec(data,dictionary,encode=False):
    try:
        import zstandard as zs
    except ImportError:
        if not shutil.which('zstd'): raise RuntimeError('Install zstandard: python -m pip install zstandard')
        return subprocess.run(['zstd','-q','-c','-D',str(dictionary)]+([] if encode else ['-d']),input=data,capture_output=True,check=True).stdout
    d=zs.ZstdCompressionDict(dictionary.read_bytes())
    return zs.ZstdCompressor(dict_data=d).compress(data) if encode else zs.ZstdDecompressor(dict_data=d).decompress(data,max_output_size=64*1024*1024)
def decode(data,d):
    if data[8:12]!=bytes.fromhex('28b52ffd'): raise ValueError('Unsupported wrapper')
    raw=codec(data[8:],d)
    if len(raw)!=struct.unpack_from('<I',data,4)[0]: raise ValueError('Size mismatch')
    return ET.fromstring(raw)
def encode(root,old,d):
    raw=ET.tostring(root,encoding='utf-8',xml_declaration=True)
    new=old[:4]+struct.pack('<I',len(raw))+codec(raw,d,True)
    assert ET.tostring(decode(new,d))==ET.tostring(root)
    return new
def resource(t):
    return next((x.get('value') for x in t.iter('String') if x.get('name')=='resourceName'),'')
def clone(t,name):
    c=copy.deepcopy(t); c.set('trackName',name)
    for x in c.iter():
        if x.tag in ('Track','Event') and 'guid' in x.attrib: x.set('guid',str(uuid.uuid4()))
    return c
def process(src,out,layers,recall,d):
    src,out,d=map(pathlib.Path,(src,out,d))
    if src.resolve()==out.resolve() or out.exists(): raise ValueError('Chọn tên ZIP mới.')
    if isinstance(layers,int): layers=[layers]*3
    if len(layers)!=3 or any(not 1<=x<=10 for x in layers) or not 0<=recall<=5: raise ValueError('Mức sáng 1–10, biến về 0–5')
    report=[]; changed=0
    with zipfile.ZipFile(src) as z:
        if z.testzip(): raise ValueError('Input CRC error')
        packs=[n for n in z.namelist() if re.search(r'/Actor_\d+_Actions\.pkg\.bytes$',n)]
        if len(packs)!=1: raise ValueError('Cần ZIP mod gốc chứa đúng một Actor Actions')
        pack=packs[0]; hero=re.search(r'Actor_(\d+)_',pack).group(1)
        with zipfile.ZipFile(io.BytesIO(z.read(pack))) as q:
            if q.testzip(): raise ValueError('Inner CRC error')
            changes={}; template=None; skin_ids=set(); roots={}
            for n in q.namelist():
                if not re.search(r'/skill/(?:S[12](?:B\d+|E\d+)?|U1(?:B\d+|E\d+)?)\.xml$',n,re.I): continue
                try: root=decode(q.read(n),d)
                except Exception: report.append(n+': bỏ qua định dạng chưa hỗ trợ'); continue
                roots[n]=root
                for t in root.iter('Track'):
                    res=resource(t) or ''
                    m=re.search(r'/hero_skill_effects/'+hero+r'_[^/]+/(\d+)/',res,re.I)
                    if m and t.get('enabled')=='true': skin_ids.add(m.group(1))
            if len(skin_ids)!=1: raise ValueError('Không nhận diện được duy nhất một mã skin từ hiệu ứng đang bật: '+str(skin_ids))
            skin=next(iter(skin_ids)); report.append('Hero '+hero+' / Skin '+skin)
            counts=[0,0,0]
            for n,root in roots.items():
                idx=0 if n.rsplit('/',1)[-1].upper().startswith('S1') else 1 if n.rsplit('/',1)[-1].upper().startswith('S2') else 2
                hits=[]
                for a in root.iter('Action'):
                    for t in list(a):
                        res=resource(t) or ''
                        if t.tag=='Track' and t.get('enabled')=='true' and t.get('eventType')=='TriggerParticle' and re.search(r'/hero_skill_effects/'+hero+r'_[^/]+/'+skin+r'/',res,re.I) and not re.search('warning|indicator|hurt|buff',res,re.I): hits.append((a,t))
                if any('Bright' in t.get('trackName','') for t in root.iter('Track')): raise ValueError('Dùng ZIP gốc, không dùng bản đã tăng sáng')
                if hero=='107' and skin=='10714':
                    hits=[(a,t) for a,t in hits if n.rsplit('/',1)[-1] in SKILLS and (resource(t) or '').lower()==(FX+'zhaoyunn_attack'+SKILLS[n.rsplit('/',1)[-1]]+'_spell01').lower()]
                for a,t in hits:
                    counts[idx]+=1
                    if idx==1: template=copy.deepcopy(t)
                    for i in range(1,layers[idx]): a.insert(list(a).index(t)+i,clone(t,t.get('trackName','Particle')+'Bright'+str(i)))
                if hits and layers[idx]>1: changes[n]=encode(root,q.read(n),d); report.append(n+': '+str(len(hits))+' track ×'+str(layers[idx]))
            for i,c in enumerate(counts):
                if not c: report.append('Chiêu '+str(i+1)+': không có track phù hợp, giữ nguyên')
            if recall:
                # Recall injection is only validated structurally for the original Zephys layout.
                if hero!='107' or skin!='10714' or template is None: report.append('Biến về: chưa hỗ trợ skin này, giữ nguyên')
                else:
                    n=PREFIX+'10714_Back.xml'; root=decode(q.read(n),d); actions=list(root.iter('Action'))
                    if len(actions)!=1 or any('Particle' in t.get('eventType','') for t in root.iter('Track')): raise ValueError('Unexpected recall structure')
                    a=actions[0]
                    for i in range(recall):
                        t=clone(template,'RecallBright'+str(i+1)); e=t.find('Event'); e.set('time','0.000'); e.set('length','7.000')
                        for x in e.iter():
                            if x.tag=='String' and x.get('name')=='resourceName': x.set('value','Prefab_Skill_Effects/Hero_Skill_Effects/107_ZhaoYun/10714/huicheng_tongyong_01')
                            if x.tag=='Vector3' and x.get('name')=='bindPosOffset': x.attrib.update(x='0.000',y='0.000',z='0.000')
                        a.append(t)
                    changes[n]=encode(root,q.read(n),d); report.append('Biến về: thêm '+str(recall)+' lớp thử nghiệm')
            if not changes: raise ValueError('Không có thay đổi phù hợp; không xuất ZIP giả tăng sáng')
            buf=io.BytesIO()
            with zipfile.ZipFile(buf,'w') as w:
                for info in q.infolist(): w.writestr(copy.copy(info),changes.get(info.filename,q.read(info)))
            with zipfile.ZipFile(io.BytesIO(buf.getvalue())) as v:
                assert v.testzip() is None
                assert {n for n in q.namelist() if q.read(n)!=v.read(n)}==set(changes)
        try:
            with zipfile.ZipFile(out,'x') as w:
                for info in z.infolist(): w.writestr(copy.copy(info),buf.getvalue() if info.filename==pack else z.read(info))
            with zipfile.ZipFile(out) as v:
                assert v.testzip() is None and set(v.namelist())==set(z.namelist())
                assert all(v.read(n)==z.read(n) for n in z.namelist() if n!=pack)
        except Exception:
            out.unlink(missing_ok=True); raise
    return '\n'.join(report)+'\nCRC OK. Chưa kiểm thử trong game.'
def gui():
    import tkinter as tk
    from tkinter import filedialog,messagebox,ttk
    r=tk.Tk();r.title('TẤN TRÍ AOV | AUTO BRIGHT 2.0');r.geometry('630x460')
    src=tk.StringVar(); vals=[tk.StringVar(value='5') for _ in range(3)]; recall=tk.StringVar(value='3')
    ttk.Label(r,text='TẤN TRÍ AOV – AUTO BRIGHT 2.0',font=('Arial',18,'bold')).pack(pady=15)
    ttk.Button(r,text='Chọn ZIP gốc',command=lambda:src.set(filedialog.askopenfilename(filetypes=[('ZIP','*.zip')]))).pack(); ttk.Entry(r,textvariable=src,width=75).pack(pady=8)
    f=ttk.Frame(r);f.pack(pady=8)
    for i,v in enumerate(vals):
        ttk.Label(f,text='Chiêu '+str(i+1)).grid(row=i,column=0,padx=10,pady=5);ttk.Combobox(f,textvariable=v,values=list(range(1,11)),state='readonly',width=10).grid(row=i,column=1)
    ttk.Label(f,text='Biến về (Zephys, thử nghiệm)').grid(row=3,column=0,pady=5);ttk.Combobox(f,textvariable=recall,values=list(range(6)),state='readonly',width=10).grid(row=3,column=1)
    presets=ttk.Frame(r);presets.pack(pady=10)
    for name,num in [('Nhẹ X2',2),('Mạnh X3',3),('Siêu X5',5),('Cực X7',7),('Max X10',10)]:
        ttk.Button(presets,text=name,command=lambda n=num:[v.set(str(n)) for v in vals]).pack(side='left',padx=2)
    ttk.Label(r,text='X7–X10: thử nghiệm, có thể lag. Dùng ZIP gốc.').pack()
    def run():
        if not src.get(): return messagebox.showerror('Lỗi','Chọn ZIP gốc')
        out=filedialog.asksaveasfilename(defaultextension='.zip',initialfile='TAN_TRI_Bright.zip')
        if not out:return
        try:
            result=process(src.get(),out,[int(v.get()) for v in vals],int(recall.get()),BASE/'zstd_dict.bin'); pathlib.Path(out+'.txt').write_text(result,encoding='utf-8');messagebox.showinfo('Kết quả',result)
        except Exception as e: messagebox.showerror('Lỗi',str(e))
    ttk.Button(r,text='XUẤT ZIP',command=run).pack(pady=15);r.mainloop()
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('input',nargs='?');p.add_argument('output',nargs='?');p.add_argument('--layers',type=int,nargs=3,default=[5,5,5]);p.add_argument('--recall',type=int,default=3);p.add_argument('--dict',type=pathlib.Path,default=BASE/'zstd_dict.bin');a=p.parse_args()
    if not a.input:gui()
    elif not a.output:p.error('Specify output ZIP')
    else:print(process(a.input,a.output,a.layers,a.recall,a.dict))
