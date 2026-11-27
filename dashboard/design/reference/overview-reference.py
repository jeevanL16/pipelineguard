import sys
from xml.sax.saxutils import escape
THEMES={
 "light":dict(canvas="#F4F7F6",panel="#FFFFFF",raised="#E8EEEC",line="#CBD6D3",strong="#6F8782",text="#10201F",muted="#4A5F5C",
   crit="#C4262E",high="#A94A0C",med="#8A6410",low="#1F5FA8",pri="#0B6F5F",onpri="#FFFFFF",
   critT="#F9E9EA",highT="#F6EDE7",medT="#F3F0E7",passT="#E7F1EF"),
 "dark":dict(canvas="#0E181D",panel="#142329",raised="#1B2F36",line="#2A4048",strong="#628089",text="#E9EFEC",muted="#93A8AD",
   crit="#FF7A7A",high="#FF9F5A",med="#F0C75E",low="#7FB2E5",pri="#5CC9B0",onpri="#0A1317",
   critT="#3A3136",highT="#3A3731",medT="#373D31",passT="#203E3F")}
SANS="Instrument Sans, Inter, Arial, sans-serif"; MONO="JetBrains Mono, DejaVu Sans Mono, monospace"
def build(name):
    c=THEMES[name]; o=[]
    def R(x,y,w,h,r=0,fill="none",stroke=None,sw=1,op=1):
        s=f' stroke="{stroke}" stroke-width="{sw}"' if stroke else ""
        o.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{r}" fill="{fill}"{s} opacity="{op}"/>')
    def T(x,y,s,size=14,w=400,fill=None,anchor="start",font=SANS):
        o.append(f'<text x="{x}" y="{y}" font-family="{font}" font-size="{size}" font-weight="{w}" fill="{fill or c["text"]}" text-anchor="{anchor}">{escape(s)}</text>')
    def L(x1,y1,x2,y2,col=None,dash=None):
        d=f' stroke-dasharray="{dash}"' if dash else ""
        o.append(f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{col or c["line"]}" stroke-width="1"{d}/>')
    def shape(kind,cx,cy,s,col):
        h=s/2
        if kind=="crit": o.append(f'<polygon points="{cx},{cy-h-1} {cx+h+1},{cy} {cx},{cy+h+1} {cx-h-1},{cy}" fill="{col}"/>')
        elif kind=="high": o.append(f'<polygon points="{cx},{cy-h} {cx+h+1},{cy+h} {cx-h-1},{cy+h}" fill="{col}"/>')
        elif kind=="med": o.append(f'<rect x="{cx-h}" y="{cy-h}" width="{s}" height="{s}" fill="{col}"/>')
        elif kind=="low": o.append(f'<circle cx="{cx}" cy="{cy}" r="{h}" fill="{col}"/>')
        elif kind=="ok": o.append(f'<path d="M{cx-h} {cy} L{cx-1} {cy+h-1} L{cx+h+1} {cy-h+1}" fill="none" stroke="{col}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>')
    def badge(x,y,kind,label):
        col={"crit":c["crit"],"high":c["high"],"med":c["med"]}[kind]; tint={"crit":c["critT"],"high":c["highT"],"med":c["medT"]}[kind]
        w={"crit":76,"high":62,"med":78}[kind]
        R(x,y,w,22,4,tint); shape(kind,x+12,y+11,8,col); T(x+24,y+15.5,label,12,500,col)
    W,H=1440,780
    R(0,0,W,H,0,c["canvas"])
    # sidebar
    R(0,0,232,H,0,c["panel"]); L(232,0,232,H)
    R(24,24,3,16,0,c["text"]); R(37,24,3,16,0,c["text"]); R(24,24,16,3,0,c["text"]); R(30,24,4,3,0,c["pri"])
    T(52,39,"PipelineGuard",16,600)
    def nav(y,label,active=False,badge_n=None):
        if active: R(12,y,208,36,8,c["raised"])
        R(28,y+11,14,14,3,"none",c["muted"],1.3)
        T(54,y+23,label,14,500 if active else 400,c["text"] if active else c["muted"])
        if badge_n: R(190,y+8,22,20,5,"none",c["line"]); T(201,y+22.5,str(badge_n),12,500,c["text"],"middle")
    T(24,90,"Monitor",12,500,c["muted"]); nav(98,"Overview",True); nav(138,"Findings",False,4); nav(178,"Incidents")
    T(24,250,"Guard",12,500,c["muted"]); nav(258,"Workflows"); nav(298,"Secrets"); nav(338,"Artifacts")
    T(24,398,"Pipelines",12,500,c["muted"]); nav(406,"Pipelines"); nav(446,"Runs")
    T(24,506,"Records",12,500,c["muted"]); nav(514,"Audit log")
    L(0,716,232,716); nav(728,"Settings")
    # topbar
    L(232,64,W,64); T(260,40,"Overview",20,600)
    R(736,14,152,36,8,c["raised"]); T(812,37,"Connect repository",13,500,c["text"],"middle")
    R(900,14,140,36,8,"none",c["line"]); T(918,37,"Search",13,400,c["muted"]); R(992,22,40,20,4,c["raised"]); T(1012,36,"Ctrl K",11,500,c["muted"],"middle")
    R(1050,14,84,36,8,"none",c["line"]); R(1056,19,26,26,6,c["raised"]); R(1063,27,12,9,2,"none",c["muted"],1.3)
    o.append(f'<circle cx="1092" cy="32" r="4" fill="none" stroke="{c["muted"]}" stroke-width="1.3"/>'); o.append(f'<circle cx="1120" cy="32" r="5" fill="none" stroke="{c["muted"]}" stroke-width="1.3"/>')
    R(1144,14,218,36,8,"none",c["line"]); o.append(f'<circle cx="1160" cy="32" r="4" fill="{c["pri"]}"/>'); T(1172,37,"Connected",13,500); T(1250,37,"Updated 12s ago",12,400,c["muted"])
    R(1372,14,40,36,8,"none",c["line"])
    # posture
    T(260,112,"2 critical findings are open across 2 pipelines.",28,600)
    T(260,140,"The oldest has been open for 2 days. Start with the top item below.",15,400,c["muted"])
    for i,(n,lab,col) in enumerate([("4","Open",c["text"]),("7","Pipelines",c["text"]),("4","Runs",c["text"]),("2","Critical",c["crit"])]):
        x=1012+i*100; T(x,116,n,30,600,col); T(x,138,lab,12,500,c["muted"])
    R(260,166,574,12,6,c["crit"]); R(836,166,286,12,0,c["high"]); R(1124,166,288,12,6,c["med"]); R(1104,166,30,12,0,c["high"]) if False else None
    shape("crit",268,200,8,c["crit"]); T(282,205,"2 critical",13,500)
    shape("high",844,200,8,c["high"]); T(858,205,"1 high",13,500)
    shape("med",1132,200,8,c["med"]); T(1146,205,"1 medium",13,500)
    shape("low",1366,200,8,c["low"]); T(1412,205,"0 low",13,500,c["muted"],"end")
    # left card
    R(260,236,748,520,14,c["panel"],c["line"])
    T(284,272,"Needs attention",18,600); T(284,292,"Ordered by severity, then age",13,400,c["muted"]); T(984,272,"4 open",13,500,c["muted"],"end")
    R(284,308,700,208,10,c["critT"]); R(284,308,4,208,2,c["crit"])
    R(304,326,76,22,4,c["panel"]); shape("crit",316,337,8,c["crit"]); T(328,341.5,"Critical",12,500,c["crit"])
    T(396,342,"EVT-PG-002",13,500,c["muted"],"start",MONO); T(960,342,"Open for 2 days",13,500,c["muted"],"end")
    T(304,376,"AWS Access Key ID pattern detected in a workflow step",18,600)
    R(304,388,140,24,5,c["panel"],c["line"]); T(374,404,"pipe-payments-api",12,400,c["text"],"middle",MONO)
    R(304,424,660,44,8,"#0E181D"); R(304,424,3,44,0,c["crit"]); T(324,451,"14",13,400,"#93A8AD","start",MONO)
    T(354,451,'run: echo "AWS_ACCESS_KEY_ID=AKIAIOSFODNN7EXAMPLE"',13,400,"#E9EFEC","start",MONO)
    R(304,478,128,30,8,c["pri"]); T(368,498,"Open evidence",13,600,c["onpri"],"middle")
    R(444,478,128,30,8,c["raised"]); T(508,498,"Mark resolved",13,500,c["text"],"middle")
    T(960,498,"J and K move, Enter opens",12,400,c["muted"],"end")
    rows=[("crit","Critical","Untrusted pull request context in a run step","PG-WF-001","pipe-auth-service","2d",2/7),
          ("high","High","Workflow runs with a write-all GITHUB_TOKEN","PG-WF-005","pipe-data-pipeline","2d",2/7),
          ("med","Medium","Third-party action referenced by a mutable tag","PG-WF-019","pipe-frontend-app","2d",2/7)]
    y=532
    for i,(k,lab,title,rid,pipe,age,fr) in enumerate(rows):
        L(284,y-2,984,y-2)
        col={"crit":c["crit"],"high":c["high"],"med":c["med"]}[k]
        R(284,y+8,3,44,1.5,col); badge(300,y+10,k,lab)
        T(396,y+25,title,15,600); T(396,y+46,rid,12,500,c["muted"],"start",MONO); T(486,y+46,pipe,12,400,c["muted"],"start",MONO)
        T(984,y+25,age,14,600,c["text"],"end"); R(924,y+36,60,4,2,c["raised"]); R(924,y+36,round(60*fr),4,2,col)
        y+=70
    # right: risk vs gate
    R(1032,236,380,320,14,c["panel"],c["line"])
    T(1056,272,"Pipeline risk against the gate",18,600); T(1056,292,"Highest finding score per pipeline",13,400,c["muted"])
    gx=1056+round(0.70*332); L(gx,318,gx,520,c["strong"],"3 3"); T(gx,312,"Gate 70",12,500,c["muted"],"middle")
    data=[("pipe-payments-api",92,"crit"),("pipe-auth-service",84,"crit"),("pipe-data-pipeline",71,"high"),("pipe-frontend-app",58,"med"),("pipe-release-ci",None,"ok")]
    y=338
    for nme,v,k in data:
        col={"crit":c["crit"],"high":c["high"],"med":c["med"],"ok":c["pri"]}[k]
        T(1056,y,nme,12,400,c["text"],"start",MONO)
        if v is None:
            shape(k,1318,y-4,8,col); T(1388,y,"None open",12,500,c["muted"],"end"); R(1056,y+8,332,8,4,c["raised"])
        else:
            shape(k,1348,y-4,8,col); T(1388,y,str(v),14,600,c["text"],"end"); R(1056,y+8,332,8,4,c["raised"]); R(1056,y+8,round(332*v/100),8,4,col)
        y+=40
    # right: recent decisions
    R(1032,580,380,176,14,c["panel"],c["line"])
    T(1056,616,"Recent decisions",18,600)
    for i,(txt,t) in enumerate([("PG-WF-005 set to investigating","3m ago"),("PG-WF-001 marked resolved","41m ago"),("EVT-PG-002 opened","2d ago")]):
        yy=648+i*34; shape("ok",1062,yy-4,8,c["pri"]); T(1080,yy,txt,13,400); T(1388,yy,t,12,400,c["muted"],"end")
        if i<2: L(1056,yy+14,1388,yy+14)
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}">'+"".join(o)+'</svg>'
for n in ("light","dark"): open(f"overview-reference-{n}.svg","w").write(build(n))
