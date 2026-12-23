"""Mini App API va ruxsatlar (Telegramsiz): python tests/test_api.py"""
import os,sys,asyncio,time,json,hmac,hashlib,urllib.parse as U
import tempfile
S=os.environ.get("SHOT_DIR") or tempfile.mkdtemp(); DB=tempfile.mkdtemp()+"/api.db"
os.environ.update(BOT_TOKEN="123456:TEST",ADMIN_IDS="1",DB_PATH=DB,WEBAPP_URL="https://example.test")
sys.dont_write_bytecode=True; sys.path.insert(0,os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import bot as b, webapp, aiohttp
from aiogram.client.session.base import BaseSession
from aiogram import types as T
from aiogram.methods import *
sent=[]
class Fake(BaseSession):
    async def close(self):pass
    async def stream_content(self,*a,**k): yield b""
    async def make_request(self,bot,m,timeout=None):
        sent.append(m); base=dict(message_id=len(sent),date=int(time.time()))
        if isinstance(m,(SendMessage,SendPhoto,SendDocument)):
            base["chat"]=T.Chat(id=m.chat_id,type="private")
            if isinstance(m,SendPhoto): base["photo"]=[T.PhotoSize(file_id="PH",file_unique_id="p",width=1,height=1)]
            if isinstance(m,SendDocument): base["document"]=T.Document(file_id="DOC",file_unique_id="d")
            return T.Message(**base)
        return True
b.bot.session=Fake()
def init(uid,name="Ali",token="123456:TEST",age=0):
    d={"auth_date":str(int(time.time())-age),"query_id":"q","user":json.dumps({"id":uid,"first_name":name})}
    k=hmac.new(b"WebAppData",token.encode(),hashlib.sha256).digest()
    d["hash"]=hmac.new(k,"\n".join(f"{a}={d[a]}" for a in sorted(d)).encode(),hashlib.sha256).hexdigest()
    return U.urlencode(d)
bad=0
def ck(n,c,x=""):
    global bad; print("PASS" if c else "FAIL",n,"" if c else x); bad+=not c
async def main():
    await b.init_db();await b.seed_coordinators();await b.seed_staff()
    run=await webapp.start(b,"127.0.0.1",8099)
    async with aiohttp.ClientSession("http://127.0.0.1:8099") as s:
        async def q(uid,path,data=None,auth=None,form=None):
            h={"Authorization":"tma "+(auth if auth is not None else init(uid))}
            m="GET" if data is None and form is None else "POST"
            async with s.request(m,"/api/"+path,headers=h,json=data,data=form) as r: return r.status,await r.json()
        def F(**k):
            f=aiohttp.FormData()
            for a,v in k.items():
                if isinstance(v,tuple): f.add_field(a,v[0],filename=v[1],content_type=v[2])
                else: f.add_field(a,v)
            f._is_multipart=True
            return f
        for n,a in(("none",""),("forged",init(1,token="9:X")),("expired",init(1,age=90000))):
            c,_=await q(1,"me",auth=a);ck("auth "+n,c==401,c)
        async with s.get("/") as r: ck("index",r.status==200 and "Content-Security-Policy" in r.headers)
        for p in("/bot.py","/.env","/bot.db","/..%2f.env","/static/../.env"):
            async with s.get(p) as r: ck("not served "+p,r.status==404,r.status)
        c,j=await q(50,"me");ck("me new",c==200 and not j["student"] and not j["coordinator"],j)
        for p in("directory","applications/mine","tickets/mine"): c,_=await q(50,p);ck("unregistered denied "+p,c==403,c)
        for p in("overview","students","people","log"): c,_=await q(50,"admin/"+p);ck("admin denied "+p,c==403,c)
        csvb="\ufeffTalaba ID;FIO;Guruh;Telefon\nS-1;Ali Valiyev;IT-21;90 123 45 67\nS-2;Nodira Karimova;IT-22;\nS-3;Excel Buzgan;IT-22;9,98901E+11\n;Yo'q;;\n".encode()
        c,_=await q(50,"admin/students/import",form=F(file=(csvb,"a.csv","text/csv")));ck("import denied",c==403,c)
        c,j=await q(1,"admin/students/import",form=F(file=(csvb,"a.csv","text/csv")));ck("import",j=={"added":2,"updated":0,"skipped":2,"bad_rows":[4,5]},j)
        c,j=await q(1,"admin/students/import",form=F(file=(b"a,b\n1,2","a.csv","text/csv")));ck("bad csv",c==400,j)
        async def contact(u,phone): await b.dp.feed_update(b.bot,T.Update(update_id=99,message=T.Message(message_id=1,date=int(time.time()),chat=T.Chat(id=u,type="private"),from_user=T.User(id=u,is_bot=False,first_name="Ali"),contact=T.Contact(phone_number=phone,first_name="x",user_id=u))))
        async def reg(u,sid,name="Ism Familiya"): return await q(u,"register",{"student_id":sid,"full_name":name})
        c,_=await reg(50,"S-1");ck("phone needed first",c==400,c)
        await contact(50,"+998901234567");await contact(51,"998900000051");await contact(52,"998900000052")
        c,j=await reg(50,"s-1");ck("auto registered",j=={"status":"active"},j)
        c,j=await reg(51,"S-1");ck("taken -> pending",j=={"status":"pending"},j)
        c,j=await reg(52,"S-9","Yangi Talaba");ck("unknown -> pending same answer",j=={"status":"pending"},j)
        c,_=await q(52,"applications/mine");ck("pending denied",c==403,c)
        c,j=await q(1,"admin/overview");pend=j["pending"];ck("pending listed",len(pend)==2 and pend[0]["blocked"] and not pend[1]["blocked"],j)
        c,_=await q(1,f"admin/registrations/{pend[0]['id']}/approve",{});ck("taken cannot be approved",c==400,c)
        c,_=await q(50,f"admin/registrations/{pend[1]['id']}/approve",{});ck("student cannot approve",c==403,c)
        sent.clear();c,_=await q(1,f"admin/registrations/{pend[1]['id']}/approve",{});ck("approve",c==200 and any(m.chat_id==52 for m in sent),c)
        c,_=await q(52,"applications/mine");ck("approved in",c==200,c)
        c,_=await q(1,f"admin/registrations/{pend[0]['id']}/reject",{});c,j=await q(51,"me");ck("reject",j["registration"]=="rejected",j)
        c,j=await reg(51,"S-2");ck("retry after reject, no phone in db -> pending",j=={"status":"pending"},j)
        c,j=await q(1,"admin/students?q=%25");ck("search wildcard is literal",j==[],j)
        c,j=await q(1,"admin/students?q=ali");ck("search",len(j)==1 and j[0]["linked"],j)
        c,_=await q(1,f"admin/students/{j[0]['id']}/delete",{});ck("linked not deletable",c==400,c)
        c,j=await q(1,"admin/people",{"role":"teacher","name":"Test O'qituvchi","faculty":"it"});ck("teacher added",c==200,j)
        c,_=await q(30,"login",{"code":j["code"]});c,m=await q(30,"me");ck("teacher login",m["staff"] and m["staff"]["position"]=="O'qituvchi",m)
        c,_=await q(30,"admin/people");ck("teacher not admin",c==403,c)
        c,j=await q(1,"admin/people",{"role":"super_admin","name":"Hacker"});ck("unknown role refused",c==400,c)
        c,j=await q(1,"admin/people",{"role":"coordinator","name":"Yangi Koord","direction":"Sport"})
        await q(31,"login",{"code":j["code"]});c,m=await q(50,"directory");ck("new coordinator listed",any(x["name"]=="Yangi Koord" for x in m["coordinators"]))
        c,j=await q(1,"admin/people");pid=next(x["id"] for x in j["items"] if x["name"]=="Yangi Koord")
        c,_=await q(1,f"admin/people/coordinator/{pid}/admin",{"value":True});c,m=await q(31,"me");ck("made admin",m["coordinator"]["is_admin"] and not m["is_super"],m)
        c,_=await q(31,"admin/people");ck("admin is not super admin",c==403,c)
        c,_=await q(1,f"admin/people/coordinator/{pid}/active",{"value":False});c,_=await q(31,"stats");ck("blocked at once",c==403,c)
        c,m=await q(50,"directory");ck("blocked not listed",not any(x["name"]=="Yangi Koord" for x in m["coordinators"]))
        c,j=await q(1,"admin/log");ck("audit log",len(j)>=6,j)
        for p in("applications","stats","broadcasts","tickets"): c,_=await q(50,p);ck("student denied "+p,c==403,c)
        for p in("busy","export"): c,_=await q(50,p,{});ck("student denied "+p,c==403,c)
        c,_=await q(50,"broadcasts",form=F(text="x",target="all"));ck("student broadcast denied",c==403,c)
        c,_=await q(50,"login",{"code":"timur123"});ck("old login refused",c==400,c)
        code=(await b.fetch_one("select invite_code from coordinators where login='timur123'"))[0]
        c,_=await q(10,"login",{"code":code});ck("coord login",c==200)
        st=await b.fetch_one("select * from staff where login='erkinjon123'")
        c,_=await q(20,"login",{"code":st["invite_code"]});ck("staff login",c==200)
        sent.clear();c,j=await q(50,"applications",form=F(coord_key="timur",note="Salom"));ck("apply",c==200 and any(m.chat_id==10 for m in sent),j)
        c,j=await q(50,"applications",form=F(coord_key="timur",file=(b"PDF","a.pdf","application/pdf")));ck("apply file",c==200,j)
        c,_=await q(50,"applications",form=F(coord_key="zzz",note="x"));ck("bad coordinator",c==400,c)
        c,j=await q(50,"applications",form=F(coord_key="timur",name="Soxta",phone="1"));row=await b.fetch_one("select * from applications order by id desc");ck("identity from profile, not form",row["student_name"]=="Ali Valiyev" and row["phone"]=="+998901234567",dict(row))
        await b.execute("delete from applications where id=3")
        c,j=await q(50,"applications",form=F(coord_key="timur",file=(b"x"*(12<<20),"a.bin","application/octet-stream")));ck("too big",c==413,(c,j))
        c,j=await q(10,"applications");ck("coord list",j["total"]==2 and j["items"][0]["has_file"] and j["items"][0]["student_id"]=="S-1",j)
        c,_=await q(50,"applications/1/reply",{"key":"solved"});ck("student reply denied",c==403)
        c,_=await q(10,"applications/1/reply",{"key":"solved"});ck("reply",c==200)
        c,j=await q(50,"applications/mine");ck("mine",j[1]["status"]=="Hal qilindi",j)
        c,_=await q(10,"applications/2/file",{});ck("file to chat",c==200)
        c,_=await q(10,"export",{});ck("export",c==200)
        c,_=await q(10,"busy",{"busy":True});c,j=await q(10,"me");ck("busy",j["coordinator"]["is_busy"])
        c,j=await q(1,"me");ck("env admin",j["coordinator"]["is_admin"] and not j["coordinator"]["linked"])
        c,j=await q(10,"broadcasts",form=F(text="Ertaga yig'ilish",target="all",send_at="2099-01-01T09:00",repeat="weekly"));ck("schedule",c==200,j)
        c,_=await q(10,"broadcasts",form=F(text="x",target="all",send_at="2020-01-01T09:00"));ck("past refused",c==400)
        sent.clear();c,_=await q(10,"broadcasts",form=F(text="hi",target="students"));await asyncio.sleep(.5);ck("broadcast now",c==200 and any(m.chat_id==50 for m in sent))
        c,j=await q(50,"tickets",{"staff_id":st["id"],"text":"Salom, savolim bor"});ck("ticket",c==200,j)
        c,_=await q(66,"tickets/1");ck("stranger ticket denied",c==403)
        c,_=await q(66,"tickets/1/messages",{"text":"x"});ck("stranger msg denied",c==403)
        c,_=await q(50,"tickets/1/close",{});ck("student close denied",c==403)
        c,_=await q(20,"tickets/1/messages",{"text":"Marhamat, yozing"});c,j=await q(50,"tickets/1");ck("thread",len(j["messages"])==2 and j["messages"][0]["mine"] and not j["messages"][1]["mine"],j)
        c,j=await q(20,"tickets");ck("staff list",j[0]["student"]=="Ali",j)
        await b.dp.feed_update(b.bot,T.Update(update_id=1,message=T.Message(message_id=1,date=int(time.time()),chat=T.Chat(id=50,type="private"),from_user=T.User(id=50,is_bot=False,first_name="A"),text="/start")))
        ck("/start opens app","web_app" in str(sent[-1]) and "ReplyKeyboardRemove" in repr(sent[-2]))
    print("API failures:",bad)
    if bad and "--serve" not in sys.argv: sys.exit(1)
    if "--serve" in sys.argv:
        open(S+"/urls.json","w").write(json.dumps({k:f"http://127.0.0.1:8099/#"+U.urlencode({"tgWebAppData":init(u),"tgWebAppVersion":"8.0","tgWebAppPlatform":"ios"}) for k,u in(("student",50),("coord",10),("staff",20),("super",1),("new",99),("pending",51))}))
        await asyncio.sleep(40)
    await run.cleanup()
asyncio.run(main())
