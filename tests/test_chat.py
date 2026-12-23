"""Chat rejimidagi barcha oqimlar (Telegramsiz): python tests/test_chat.py"""
import os,sys,asyncio,time,logging
import tempfile
S=tempfile.mkdtemp()
os.environ.update(BOT_TOKEN="123456:TEST",ADMIN_IDS="1",DB_PATH=S+"/test.db",WEBAPP_URL="")
sys.dont_write_bytecode=True
sys.path.insert(0,os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import bot as b
from aiogram.client.session.base import BaseSession
from aiogram import types as T
from aiogram.methods import *
from aiogram.exceptions import TelegramBadRequest
sent=[];mid=[1000]
class Fake(BaseSession):
    async def close(self):pass
    async def stream_content(self,*a,**k): yield b""
    async def make_request(self,bot,m,timeout=None):
        sent.append(m)
        txt=getattr(m,"text",None)
        if isinstance(m,SendMessage):
            if len(m.text)>4096: raise TelegramBadRequest(m,"message is too long")
            if m.parse_mode=="HTML":
                import re
                if re.search(r"<(?!/?(b|i|code)>)",m.text): raise TelegramBadRequest(m,"can't parse entities")
        if isinstance(m,(SendMessage,SendPhoto,SendDocument)):
            mid[0]+=1
            return T.Message(message_id=mid[0],date=int(time.time()),chat=T.Chat(id=m.chat_id,type="private"),text=txt).as_(bot)
        return True
b.bot.session=Fake()
n=[0];errs=[]
def user(u): return T.User(id=u,is_bot=False,first_name=f"U{u}")
async def feed(**k):
    n[0]+=1; sent.clear()
    try: await b.dp.feed_update(b.bot,T.Update(update_id=n[0],**k))
    except Exception as e: errs.append(repr(e)); print("  EXC",repr(e))
    return list(sent)
def msg(u,text=None,**k):
    mid[0]+=1
    return T.Message(message_id=mid[0],date=int(time.time()),chat=T.Chat(id=u,type="private"),from_user=user(u),text=text,**k)
async def say(u,text=None,**k): return await feed(message=msg(u,text,**k))
async def tap(u,data): return await feed(callback_query=T.CallbackQuery(id="1",from_user=user(u),chat_instance="1",data=data,message=msg(u,"x")))
def tx(r): return " | ".join(str(getattr(m,"text","") or type(m).__name__) for m in r)
bad=0
def ck(name,c,r=None):
    global bad
    print("PASS" if c else "FAIL",name, "" if c else tx(r or [])[:300]); bad+=not c
photo=[T.PhotoSize(file_id="F",file_unique_id="f",width=1,height=1)]
async def main():
    await b.init_db();await b.seed_coordinators();await b.seed_staff();await b.init_db();await b.seed_coordinators()
    code=lambda t,l:b.fetch_one(f"select * from {t} where login=?",(l,))
    r=await say(50,"/start");ck("start asks phone","request_contact=True" in str(r),r)
    r=await say(50,b.BTN_MY_APPS);ck("unregistered blocked","ro'yxatdan" in tx(r),r)
    r=await tap(50,"coord_timur");ck("unregistered button blocked",not any(isinstance(m,SendMessage) for m in r),r)
    async def contact(u,owner,phone): return await say(u,contact=T.Contact(phone_number=phone,first_name="x",user_id=owner))
    r=await contact(50,51,"998901234567");ck("foreign contact refused","❗" in tx(r),r)
    await b.accounts.upsert_student({"student_id":"S-1","full_name":"Ali <b & Vali","phone":"+998 90 123 45 67"})
    await contact(50,50,"998901234567");await say(50,"s-1");r=await say(50,"Ali Vali");ck("student registered","✅" in tx(r),r)
    r=await say(50,"/start");ck("start",b.BTN_CONTACT_STAFF in str(r),r)
    await contact(67,67,"998907777777");await say(67,"S-1");r=await say(67,"Boshqa Odam");ck("taken id goes to admin","⏳" in tx(r) and any(getattr(m,"chat_id",0)==1 for m in r),r)
    r=await say(67,b.BTN_STUDENT);ck("pending blocked","⏳" in tx(r),r)
    # old attack
    await say(66,b.BTN_COORDINATOR);r=await say(66,"asilbek123");ck("old login attack refused","❌" in tx(r),r)
    ck("attacker not coord",not await b.is_coordinator(66))
    r=await say(66,"/cancel")
    r=await say(66,"/codes");ck("codes denied","⛔" in tx(r),r)
    r=await say(66,"/newcode asilbek123");ck("newcode denied","⛔" in tx(r),r)
    r=await say(1,"/codes");ck("admin codes",len(r)==4 and "timur123" in tx(r),r)
    tim=(await code("coordinators","timur123"))["invite_code"]
    await say(10,b.BTN_COORDINATOR);r=await say(10,tim.lower());ck("coord login","🎉" in tx(r),r)
    await say(66,b.BTN_COORDINATOR);r=await say(66,tim);ck("linked code refused elsewhere","❌" in tx(r),r);await say(66,"/cancel")
    nur=(await code("coordinators","nurbek123"))["invite_code"]
    await say(11,b.BTN_COORDINATOR);await say(11,nur)
    # application, hostile name and long caption
    async def apply(last,**k):
        await say(50,b.BTN_STUDENT);await tap(50,"coord_timur");return await say(50,last,**k)
    r=await apply(b.BTN_SKIP_FILE);ck("apply html name reaches coord+student",any(getattr(m,"chat_id",0)==10 and "&lt;b" in (getattr(m,"text","") or "") for m in r) and "🎉" in tx(r),r)
    r=await apply(None,photo=photo,caption="x"*1000);ck("apply photo",any(isinstance(m,SendPhoto) for m in r) and "🎉" in tx(r),r)
    r=await apply("z"*3500);ck("long note rejected","3000" in tx(r),r);r=await say(50,"note");ck("then ok","🎉" in tx(r),r)
    rows=await b.fetch_all("select app_code from applications");ck("codes unique",[x[0] for x in rows]==["#AR-101","#AR-102","#AR-103"])
    for u in(66,11):
        r=await tap(u,"qrep:1:solved");ck(f"quick reply denied {u}",not any(isinstance(m,SendMessage) for m in r),r)
    r=await tap(10,"qrep:1:solved");ck("quick reply ok",any(getattr(m,"chat_id",0)==50 for m in r),r)
    r=await say(50,b.BTN_MY_APPS);ck("my apps","Hal qilindi" in tx(r),r)
    for t in(b.BTN_APPLICATIONS,b.BTN_STATS,b.BTN_BUSY_TOGGLE,b.BTN_EXPORT_CSV,b.BTN_SCHEDULED):
        r=await say(10,t);ck("coord "+t,r and "⛔" not in tx(r),r)
        r=await say(66,t);ck("denied "+t,"ro'yxatdan" in tx(r),r)
    for t in(b.BTN_FAC_IT,b.BTN_FAC_SOCIAL): r=await say(50,t);ck(t,"👤" in tx(r),r)
    # broadcast now / scheduled
    async def bc(): 
        await say(10,b.BTN_BROADCAST);await say(10,"Salom");await say(10,"Sayt | https://a.uz");await tap(10,"target_all")
    await bc();r=await tap(10,"when_now");ck("preview","Tasdiqlaysizmi" in tx(r),r)
    await tap(10,"confirm_yes");await asyncio.sleep(.6);ck("broadcast sent","✅" in tx(sent),sent)
    await bc();await tap(10,"when_later");await say(10,"2099-01-01 09:00");await tap(10,"rep_daily");r=await tap(10,"confirm_yes");ck("scheduled","🗓" in tx(r),r)
    await b.execute("update scheduled_messages set send_at='2020-01-01 09:00:00'");sent.clear();await b.process_due()
    m=await b.fetch_one("select * from scheduled_messages");ck("scheduled ran and rolled",m["sent_count"]>0 and m["send_at"]>b.now_str())
    r=await say(10,b.BTN_SCHEDULED);ck("list scheduled","#1" in tx(r),r)
    await tap(66,"sched_cancel_1");ck("cancel denied",(await b.fetch_one("select status from scheduled_messages"))[0]=="pending")
    await tap(10,"sched_cancel_1");ck("cancel ok",(await b.fetch_one("select status from scheduled_messages"))[0]=="cancelled")
    # tickets
    st=await code("staff","erkinjon123")
    await say(20,b.BTN_STAFF_PANEL);r=await say(20,st["invite_code"]);ck("staff login","🎉" in tx(r),r)
    await say(50,b.BTN_CONTACT_STAFF);r=await tap(50,"pos_tutor");ck("choose pos",f"stf_{st['id']}" in str(r),r)
    await tap(50,f"stf_{st['id']}");r=await say(50,"y"*3400);ck("ticket",any(getattr(m,"chat_id",0)==20 for m in r),r)
    r=await say(20,b.BTN_OPEN_TICKETS);ck("open tickets","view_1" in str(r),r)
    await tap(20,"ans_1");r=await say(20,"javob"+"q"*3000);ck("staff answer",any(getattr(m,"chat_id",0)==50 for m in r),r)
    r=await say(50,"rahmat",reply_to_message=msg(50,"📩 javobi (#T1)"));ck("student native reply",any(getattr(m,"chat_id",0)==20 for m in r),r)
    r=await say(66,"hack",reply_to_message=msg(66,"#T1"));ck("stranger reply denied","ro'yxatdan" in tx(r),r)
    r=await say(20,"ok",reply_to_message=msg(20,"🎫 #T1"));ck("staff native reply",any(getattr(m,"chat_id",0)==50 for m in r),r)
    r=await tap(20,"view_1");ck("long history",sum(isinstance(m,SendMessage) for m in r)>=2,r)
    await tap(50,"cont_1");await tap(20,"cls_1");r=await say(50,"yana");ck("closed stays closed","yopilgan" in tx(r),r)
    # logout / reset
    await say(10,b.BTN_LOGOUT);ck("logout",not await b.is_coordinator(10))
    await say(10,b.BTN_COORDINATOR);r=await say(10,tim);ck("re-login","🎉" in tx(r),r)
    await say(1,"/newcode timur123");ck("reset unlinks",not await b.is_coordinator(10))
    await say(10,b.BTN_COORDINATOR);r=await say(10,tim);ck("old code dead","❌" in tx(r),r)
    print("handler exceptions:",errs,"failures:",bad)
    if errs or bad: sys.exit(1)
asyncio.run(main())
