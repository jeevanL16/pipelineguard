import math
U=56
def P(a,b,z=0): return ((a-b)*U, (a+b)*U/2 - z)
def poly(pts, fill, stroke="#6F8782", sw=1, op=1):
    d=" ".join(f"{x:.1f},{y:.1f}" for x,y in pts)
    return f'<polygon points="{d}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}" stroke-linejoin="round" opacity="{op}"/>'
def box(a0,a1,b0,b1,z0,z1,top,left,right,stroke="#6F8782"):
    t=[P(a0,b0,z1),P(a1,b0,z1),P(a1,b1,z1),P(a0,b1,z1)]
    l=[P(a0,b1,z0),P(a1,b1,z0),P(a1,b1,z1),P(a0,b1,z1)]   # face b=b1
    r=[P(a1,b0,z0),P(a1,b1,z0),P(a1,b1,z1),P(a1,b0,z1)]   # face a=a1
    return poly(l,left,stroke)+poly(r,right,stroke)+poly(t,top,stroke)
INK="#10201F"; MUT="#4A5F5C"; LINE="#6F8782"; PRI="#0B6F5F"
PAN=("#FFFFFF","#E1EAE7","#C9D8D4")
PRIC=("#0B6F5F","#095A4D","#074A3F")
SEV={"critical":("#C4262E","#A21F26","#861920"),"high":("#A94A0C","#8C3D0A","#733208"),"medium":("#8A6410","#72540D","#5E450B"),"ok":PRIC}
gates=[("Sources","Repo, YAML, logs,","build artifacts"),
       ("Parse","Reads each workflow","into a tree"),
       ("Detect","23 rules, 5 secret","detectors, verifier"),
       ("Score","0 to 100; CI gate","threshold is 70"),
       ("Record","Findings and an","append-only audit log"),
       ("Act","Dashboard, CI gate,","reports, triage")]
tiles=[0,0,0,0,0,0]
packet=["high","critical","high","medium","ok"]
A=lambda k: 2.0+2.7*k
out=[]
# ground rail + plates
out.append(poly([P(0.6,-0.2),P(A(5),-0.2),P(A(5),0.2),P(0.6,0.2)],"#DCE6E3",LINE,1))
for k in range(6):
    a=A(k)
    # flat contact shadow
    sh=[P(a-1.0+0.5,-1.5+0.5),P(a+1.0+0.5,-1.5+0.5),P(a+1.0+0.5,1.5+0.5),P(a-1.0+0.5,1.5+0.5)]
    out.append(poly(sh,"#10201F",none:="none",0,0.07) if False else f'<polygon points="{" ".join(f"{x:.1f},{y:.1f}" for x,y in sh)}" fill="#10201F" opacity="0.07"/>')
for k in range(6):
    a=A(k)
    out.append(box(a-1.0,a+1.0,-1.5,1.5,0,7,*PAN))
    # tiles on plate (nodes in this stage)
    n=tiles[k]
    for i in range(n):
        b=-1.05+ (2.1/(max(n-1,1)))*i if n>1 else 0
        if k in (0,) : bb=b
        else: bb=b
        out.append(box(a-0.75,a-0.35,bb-0.22,bb+0.22,7,13,"#F4F7F6","#DCE6E3","#C3D3CF"))
# order: gates far->near with packets between
PK=[("n",None),("n",None),("critical",None),("high",None),("ok",None),("ok",None)]
NEUTRAL=("#FFFFFF","#DCE6E3","#C3D3CF")
def gate(k):
    a=A(k); s=[]
    s.append(box(a-0.22,a+0.22,-1.15,-0.75,7,92,*PAN))     # far post
    kind=PK[k][0]
    col=NEUTRAL if kind=="n" else SEV[kind]
    s.append(box(a-0.22,a+0.22,-0.22,0.22,7,27,*col))        # packet inside the opening
    s.append(box(a-0.22,a+0.22,0.75,1.15,7,92,*PAN))       # near post
    return s
def lintel(k):
    a=A(k)
    s=[box(a-0.22,a+0.22,-1.15,1.15,92,110,*PAN)]
    s.append(box(a-0.14,a+0.14,-0.32,0.32,110,115,*(PRIC if k>=4 else ("#A9BAB6","#8FA3A0","#7B908C")),stroke=(PRI if k>=4 else LINE)))
    return s
for k in range(6):
    out+=gate(k)
    out+=lintel(k)
# labels
lab=[]
for k,(t,s1,s2) in enumerate(gates):
    x,y=P(A(k),0,115)
    cx,cy=x,y-62
    w=140
    lab.append(f'<g transform="translate({cx-w/2:.1f},{cy-34:.1f})"><rect width="{w}" height="60" rx="8" fill="#FFFFFF" stroke="{LINE}"/>'
               f'<text x="12" y="23" font-family="Instrument Sans, Inter, Arial, sans-serif" font-size="14" font-weight="600" fill="{INK}">{t}</text>'
               f'<text x="12" y="40" font-family="Instrument Sans, Inter, Arial, sans-serif" font-size="11.5" fill="{MUT}">{s1}</text>'
               f'<text x="12" y="53" font-family="Instrument Sans, Inter, Arial, sans-serif" font-size="11.5" fill="{MUT}">{s2}</text></g>'
               f'<line x1="{cx:.1f}" y1="{cy+26:.1f}" x2="{x:.1f}" y2="{y-3:.1f}" stroke="{LINE}" stroke-width="1"/>')
# bbox
xs=[];ys=[]
for a in (0.6,A(5)+1.5):
    for b in (-1.6,1.6):
        for z in (0,130):
            X,Y=P(a,b,z);xs.append(X);ys.append(Y)
X0,X1=min(xs)-40,max(xs)+40
Y0=min(P(A(k),0,115)[1]-100 for k in range(6)); Y1=max(ys)+30
W=X1-X0;H=Y1-Y0
svg=f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{X0:.0f} {Y0:.0f} {W:.0f} {H:.0f}" width="{W:.0f}" height="{H:.0f}"><rect x="{X0:.0f}" y="{Y0:.0f}" width="{W:.0f}" height="{H:.0f}" fill="#F4F7F6"/>'+"".join(out)+"".join(lab)+'</svg>'
open("architecture-reference.svg","w").write(svg)
print(W,H)
