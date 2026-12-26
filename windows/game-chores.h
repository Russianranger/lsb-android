/* Things that the client asks Windows for again and again, although the answer is
 * already there. Under Wine each of them is a trip to another process and back,
 * and the game's main thread waits for it.
 *
 * Network: once a second PlayOnline's library asks for the table of network
 * interfaces, twice in a row, and for three sets of traffic counters. For the
 * table, Wine opens several system files per interface. Inside PRoot, on a
 * handheld with many interfaces, the game stood still for up to 100 ms every
 * second. A question that keeps coming back is answered from memory here, and a
 * helper thread asks it again every ten seconds.
 *
 * Window: every second frame the client asks for the size of a window part, such
 * as the height of a caption. Wine loads three fonts to answer that. The answer
 * is kept for ten seconds.
 *
 * Input: every look at the keyboard or the mouse makes Wine collect new input
 * first. The game's own message poll has just done that. Once in four
 * milliseconds is enough.
 *
 * Locks: PlayOnline's library guards its data with about ten pairs of lock and
 * unlock per frame. They are kernel objects with names, so that several programs
 * could share them, but here only the game's main thread uses them. It takes them
 * without asking, until another thread wants one or there is a second handle.
 *
 * Only import slots change, in memory. If a part does not find its slot, it stays
 * off. Included by frame-rate.c; what leaves the process are counts and times. */
#ifndef LSB_GAME_CHORES_H
#define LSB_GAME_CHORES_H
#include <winternl.h>

enum {CHORE_NETWORK=1,CHORE_WINDOW=2,CHORE_INPUT=4,CHORE_LOCKS=8};
static DWORD chore_thread; /* the game's main thread */

static const char *wanted_import;static void **wanted_slot;
static BOOL match_import(void **target,const char *dll,const char *name,uint32_t ordinal,unsigned module){
    (void)dll;(void)ordinal;(void)module;
    if(wanted_slot||!name||strcmp(name,wanted_import))return FALSE;
    wanted_slot=target;return TRUE;
}
static void **import_slot(HMODULE module,const char *name){
    wanted_import=name;wanted_slot=NULL;imports(module,0,match_import);return wanted_slot;
}
static BOOL take_import(HMODULE module,const char *name,void *replacement,void **original){
    void **slot=import_slot(module,name);
    if(!slot||*slot==replacement||*original)return FALSE;
    *original=*slot;return redirect(slot,replacement); /* the original first: other threads may call at once */
}

/* ---- Network ---- */
#define NET_QUESTIONS 12u
#define NET_KEY 160u          /* bytes of a question */
#define NET_ANSWER 262144u    /* bytes of an answer */
#define NET_PAIR_MS 250u      /* asked twice at once: first the size, then the content */
#define NET_SOON_MS 5000u     /* asked again within this time counts as regular ... */
#define NET_REGULAR 4u        /* ... after so many times in a row */
/* Wine 10's own requests to its network driver: a whole table, every value of one
 * row, and a single value. Its two others, an echo and a wait for changes, always pass. */
#define NET_TABLE CTL_CODE(FILE_DEVICE_NETWORK,0x400,METHOD_BUFFERED,FILE_ANY_ACCESS)
#define NET_ROW CTL_CODE(FILE_DEVICE_NETWORK,0x401,METHOD_BUFFERED,FILE_ANY_ACCESS)
#define NET_VALUE CTL_CODE(FILE_DEVICE_NETWORK,0x402,METHOD_BUFFERED,FILE_ANY_ACCESS)
typedef BOOL (WINAPI *Control)(HANDLE,DWORD,void*,DWORD,void*,DWORD,DWORD*,OVERLAPPED*);
typedef struct {
    HANDLE device;DWORD code,length,size;BYTE key[NET_KEY]; /* the question */
    BYTE *answer;DWORD got,error;BOOL ok;                   /* what came back, a refusal included */
    DWORD fetched,asked;uint32_t row;BOOL used;             /* used: since the last refresh */
} Question;
static Question net_question[NET_QUESTIONS];
static CRITICAL_SECTION net_lock;static HANDLE net_helper;
static DWORD net_fresh_ms=10000;
static Control ask_control;

static Question *net_find(HANDLE device,DWORD code,const void *key,DWORD length,DWORD size){
    for(unsigned n=0;n<NET_QUESTIONS;n++){
        Question *q=&net_question[n];
        if(q->answer&&q->device==device&&q->code==code&&q->length==length&&q->size==size&&!memcmp(q->key,key,length))return q;
    }
    return NULL;
}
static void net_keep(Question *q,const void *answer,DWORD got,BOOL ok,DWORD error){
    q->got=got<=q->size?got:0;memcpy(q->answer,answer,q->got);q->ok=ok;q->error=error;q->fetched=GetTickCount();
}
static void net_drop(Question *q){HeapFree(GetProcessHeap(),0,q->answer);memset(q,0,sizeof(*q));}
static DWORD WINAPI net_refresh(void *unused){
    (void)unused;BYTE *spare=HeapAlloc(GetProcessHeap(),0,NET_ANSWER);if(!spare)return 0;
    for(;;){
        Sleep(net_fresh_ms/10+1);
        for(unsigned n=0;n<NET_QUESTIONS;n++){
            Question due={0};Question *q=&net_question[n];
            EnterCriticalSection(&net_lock);
            if(q->answer&&q->row>=NET_REGULAR&&q->used&&GetTickCount()-q->fetched>=net_fresh_ms){due=*q;q->used=FALSE;}
            LeaveCriticalSection(&net_lock);
            if(!due.answer)continue;
            DWORD got=0;BOOL ok=ask_control(due.device,due.code,due.key,due.length,spare,due.size,&got,NULL);DWORD error=ok?0:GetLastError();
            EnterCriticalSection(&net_lock);report.chores.net_refreshed++;
            if((q=net_find(due.device,due.code,due.key,due.length,due.size))){
                if(!ok&&error==ERROR_INVALID_HANDLE)net_drop(q);else net_keep(q,spare,got,ok,error);
            }
            LeaveCriticalSection(&net_lock);
        }
    }
}
static void net_help(void){
    if(net_helper)return;
    net_helper=CreateThread(NULL,65536,net_refresh,NULL,0,NULL);
    if(net_helper)SetThreadPriority(net_helper,THREAD_PRIORITY_LOWEST);
}
static BOOL WINAPI quick_control(HANDLE device,DWORD code,void *in,DWORD length,void *out,DWORD size,DWORD *got,OVERLAPPED *overlapped){
    if((code!=NET_TABLE&&code!=NET_ROW&&code!=NET_VALUE)||overlapped||!got||!in||!out||!length||length>NET_KEY||!size||size>NET_ANSWER)
        return ask_control(device,code,in,length,out,size,got,overlapped);
    EnterCriticalSection(&net_lock);
    DWORD now=GetTickCount();Question *q=net_find(device,code,in,length,size);
    if(q){
        DWORD age=now-q->fetched;q->row=now-q->asked<NET_SOON_MS?q->row+1:0;q->asked=now;q->used=TRUE;
        if(age<NET_PAIR_MS||(q->row>=NET_REGULAR&&age<net_fresh_ms*3)){
            BOOL ok=q->ok;DWORD error=q->error;if(q->row>=NET_REGULAR)net_help();
            memcpy(out,q->answer,q->got);*got=q->got;report.chores.net_kept++;
            LeaveCriticalSection(&net_lock);
            if(!ok)SetLastError(error);
            return ok;
        }
    }
    LeaveCriticalSection(&net_lock);
    uint64_t begun=clock_now();
    BOOL ok=ask_control(device,code,in,length,out,size,got,NULL);DWORD error=GetLastError();
    uint32_t us=to_ns(clock_now()-begun)/1000;
    EnterCriticalSection(&net_lock);
    report.chores.net_asked++;if(us>report.chores.net_slowest_us)report.chores.net_slowest_us=us;
    if(!(q=net_find(device,code,in,length,size))){
        /* A free place, or the one that nobody has asked about for the longest time. */
        q=&net_question[0];now=GetTickCount();
        for(unsigned n=0;n<NET_QUESTIONS&&q->answer;n++)
            if(!net_question[n].answer||now-net_question[n].asked>now-q->asked)q=&net_question[n];
        if(q->answer)net_drop(q);
        if((q->answer=HeapAlloc(GetProcessHeap(),0,size))){
            q->device=device;q->code=code;q->length=length;q->size=size;memcpy(q->key,in,length);q->asked=now;
        }
    }
    if(q->answer)net_keep(q,out,*got,ok,error);
    LeaveCriticalSection(&net_lock);
    SetLastError(error);return ok;
}

/* ---- Window ---- */
#define METRIC_FRESH_MS 10000u
static int (WINAPI *ask_metric)(int);
static int WINAPI quick_metric(int index){
    static struct {int index,value;DWORD asked;} kept[8];static unsigned count;
    if(GetCurrentThreadId()!=chore_thread)return ask_metric(index);
    unsigned n=0;DWORD now=GetTickCount();while(n<count&&kept[n].index!=index)n++;
    if(n<count&&now-kept[n].asked<METRIC_FRESH_MS){report.chores.metric_kept++;return kept[n].value;}
    uint64_t begun=clock_now();int value=ask_metric(index);uint64_t spent=clock_now()-begun;
    uint32_t us=to_ns(spent)/1000;report.chores.metric_asked++;if(us>report.chores.metric_slowest_us)report.chores.metric_slowest_us=us;
    /* Most sizes are known at once, and those may change with the display. Keep only the slow ones. */
    if(n==count){if(spent<from_us(20)||count==sizeof(kept)/sizeof(*kept))return value;count++;}
    kept[n].index=index;kept[n].value=value;kept[n].asked=now;return value;
}

/* ---- Input ---- */
#define INPUT_FRESH_US 4000u
static BOOL (WINAPI *ask_message)(MSG*,HWND,UINT,UINT,UINT);
static DWORD (WINAPI *ask_events)(DWORD,const HANDLE*,DWORD,DWORD,DWORD);
static uint64_t input_collected;
static BOOL WINAPI seen_message(MSG *message,HWND window,UINT first,UINT last,UINT flags){
    BOOL found=ask_message(message,window,first,last,flags);
    if(GetCurrentThreadId()==chore_thread)input_collected=clock_now();
    return found;
}
static DWORD WINAPI quick_events(DWORD count,const HANDLE *handles,DWORD ms,DWORD mask,DWORD flags){
    /* Without handles and time, the only effect is that input is collected. */
    if(count||ms||flags||GetCurrentThreadId()!=chore_thread)return ask_events(count,handles,ms,mask,flags);
    if(input_collected&&clock_now()-input_collected<from_us(INPUT_FRESH_US)){report.chores.input_kept++;return WAIT_TIMEOUT;}
    DWORD result=ask_events(count,handles,ms,mask,flags);
    input_collected=clock_now();report.chores.input_asked++;return result;
}

/* ---- Locks ----
 * The main thread counts what it holds in `held` and then looks at `state`; another
 * thread sets `state` and then looks at `held`. Both do so with interlocked
 * operations, so at least one of them sees the other. From then on, that lock is
 * the kernel's for everybody.
 *
 * The library's locks have names, but a name alone lets nobody in: that takes a
 * second handle. The library's own are seen when it creates them, those of other
 * programs within a second. */
#define LOCKS 32u
#define LOCK_ALONE 300u       /* uses by the main thread alone before the kernel is left out */
#define LOCK_CHECK_MS 1000u   /* how often to ask for the number of handles */
enum {LOCK_OTHER,LOCK_WATCHED,LOCK_QUICK,LOCK_SHARED};
typedef struct {volatile HANDLE handle;volatile LONG state,held;LONG real;uint32_t alone;DWORD checked;} Lock;
static Lock lock_table[LOCKS];
static HANDLE (WINAPI *ask_mutex)(SECURITY_ATTRIBUTES*,BOOL,const char*);
static DWORD (WINAPI *ask_wait)(HANDLE,DWORD);
static BOOL (WINAPI *ask_release)(HANDLE);
static BOOL (WINAPI *ask_close)(HANDLE);

static Lock *lock_of(HANDLE handle){
    for(unsigned n=0;handle&&n<LOCKS;n++)if(lock_table[n].handle==handle)return &lock_table[n];
    return NULL;
}
static void lock_share(Lock *l){
    if(InterlockedExchange(&l->state,LOCK_SHARED)!=LOCK_SHARED)InterlockedIncrement((LONG volatile*)&report.chores.lock_shared);
}
static BOOL one_handle(HANDLE handle){
    struct {ULONG attributes,access,handles,pointers,reserved[10];} info;ULONG size=0;
    return NtQueryObject(handle,(OBJECT_INFORMATION_CLASS)0,&info,sizeof(info),&size)>=0&&info.handles==1;
}
static BOOL own_mutex(HANDLE handle){
    union {UNICODE_STRING text;BYTE room[512];} info;ULONG size=0;memset(&info,0,sizeof(info));
    return NtQueryObject(handle,(OBJECT_INFORMATION_CLASS)2,&info,sizeof(info),&size)>=0&&info.text.Length==12&&info.text.Buffer&&
        !memcmp(info.text.Buffer,L"Mutant",12)&&one_handle(handle);
}
static Lock *lock_add(HANDLE handle){
    for(unsigned n=0;handle&&n<LOCKS;n++)if(!lock_table[n].handle){
        Lock *l=&lock_table[n];l->held=l->real=0;l->alone=l->checked=0;l->state=own_mutex(handle)?LOCK_WATCHED:LOCK_OTHER;
        if(l->state==LOCK_WATCHED)report.chores.locks++;
        InterlockedExchangePointer((PVOID volatile*)&l->handle,handle);return l;
    }
    return NULL;
}
static DWORD WINAPI quick_wait(HANDLE handle,DWORD ms){
    Lock *l=lock_of(handle);
    if(GetCurrentThreadId()==chore_thread){
        if((!l&&!(l=lock_add(handle)))||l->state==LOCK_OTHER)return ask_wait(handle,ms);
        if(l->state==LOCK_QUICK){
            DWORD now=GetTickCount();
            if(!l->held&&now-l->checked>=LOCK_CHECK_MS){l->checked=now;if(!own_mutex(handle))lock_share(l);}
            InterlockedIncrement(&l->held);
            if(l->state==LOCK_QUICK){report.chores.lock_quick++;return WAIT_OBJECT_0;}
            InterlockedDecrement(&l->held);
        }
        DWORD result=ask_wait(handle,ms);report.chores.lock_kernel++;
        if(result==WAIT_OBJECT_0||result==WAIT_ABANDONED_0){l->real++;l->alone++;}
        return result;
    }
    if(l&&l->state!=LOCK_OTHER){
        lock_share(l);
        for(DWORD waited=0;l->held;waited++){if(ms!=INFINITE&&waited>=ms)return WAIT_TIMEOUT;Sleep(1);}
    }
    DWORD result=ask_wait(handle,ms);
    /* The main thread may have met this lock for the first time in the meantime. */
    if(!l&&result!=WAIT_TIMEOUT&&(l=lock_of(handle))&&l->state!=LOCK_OTHER){lock_share(l);while(l->held)Sleep(1);}
    return result;
}
static BOOL WINAPI quick_release(HANDLE handle){
    Lock *l=GetCurrentThreadId()==chore_thread?lock_of(handle):NULL;
    if(!l||l->state==LOCK_OTHER)return ask_release(handle);
    if(l->held){InterlockedDecrement(&l->held);return TRUE;}
    BOOL ok=ask_release(handle);
    /* Leave the kernel out from a moment when the main thread holds nothing. */
    if(ok&&l->real&&!--l->real&&l->alone>=LOCK_ALONE)InterlockedCompareExchange(&l->state,LOCK_QUICK,LOCK_WATCHED);
    return ok;
}
static BOOL WINAPI quick_close(HANDLE handle){
    Lock *l=lock_of(handle);
    if(l)InterlockedExchangePointer((PVOID volatile*)&l->handle,NULL); /* the number may come back as something else */
    return ask_close(handle);
}
/* The same name again is the same lock, with one more handle. */
static HANDLE WINAPI new_mutex(SECURITY_ATTRIBUTES *security,BOOL owned,const char *name){
    HANDLE handle=ask_mutex(security,owned,name);DWORD error=GetLastError();
    for(unsigned n=0;handle&&name&&error==ERROR_ALREADY_EXISTS&&n<LOCKS;n++){
        Lock *l=&lock_table[n];
        if(!l->handle||(l->state!=LOCK_QUICK&&l->state!=LOCK_WATCHED)||one_handle(l->handle))continue;
        lock_share(l);
        /* What the main thread holds by its own count, it must hold in the kernel before anybody uses the new handle. */
        if(GetCurrentThreadId()==chore_thread)while(l->held){ask_wait(l->handle,INFINITE);l->real++;InterlockedDecrement(&l->held);}
        else for(unsigned waited=0;l->held&&waited<200;waited++)Sleep(1);
    }
    SetLastError(error);return handle;
}
static BOOL quick_locks(HMODULE core){
    /* Any other way to wait for a mutex, to open one or to pass it on would miss the main thread's own count. */
    static const char *const unusual[]={"WaitForSingleObjectEx","WaitForMultipleObjects","WaitForMultipleObjectsEx","MsgWaitForMultipleObjects",
        "MsgWaitForMultipleObjectsEx","SignalObjectAndWait","RegisterWaitForSingleObject","DuplicateHandle",
        "CreateMutexW","CreateMutexExA","CreateMutexExW","OpenMutexA","OpenMutexW"};
    for(unsigned n=0;n<sizeof(unusual)/sizeof(*unusual);n++)if(import_slot(core,unusual[n]))return FALSE;
    if(!import_slot(core,"WaitForSingleObject")||!import_slot(core,"ReleaseMutex")||!import_slot(core,"CloseHandle")||!import_slot(core,"CreateMutexA"))return FALSE;
    return take_import(core,"CreateMutexA",(void*)new_mutex,(void**)&ask_mutex)&&take_import(core,"CloseHandle",(void*)quick_close,(void**)&ask_close)&&
        take_import(core,"ReleaseMutex",(void*)quick_release,(void**)&ask_release)&&
        take_import(core,"WaitForSingleObject",(void*)quick_wait,(void**)&ask_wait);
}

/* Called on the game's main thread, before its first frame. */
static void chores_ready(HMODULE main,HMODULE core,HMODULE input,HMODULE net){
    chore_thread=GetCurrentThreadId();InitializeCriticalSection(&net_lock);
    if(net&&take_import(net,"DeviceIoControl",(void*)quick_control,(void**)&ask_control))report.chores.state|=CHORE_NETWORK;
    if(main&&take_import(main,"GetSystemMetrics",(void*)quick_metric,(void**)&ask_metric))report.chores.state|=CHORE_WINDOW;
    if(main&&input&&import_slot(input,"MsgWaitForMultipleObjectsEx")&&take_import(main,"PeekMessageA",(void*)seen_message,(void**)&ask_message)&&
        take_import(input,"MsgWaitForMultipleObjectsEx",(void*)quick_events,(void**)&ask_events))report.chores.state|=CHORE_INPUT;
    if(core&&quick_locks(core))report.chores.state|=CHORE_LOCKS;
}
/* Comes with iphlpapi.dll, which the library may not have loaded yet. Loading it here also keeps it. */
static HMODULE net_module(void){return LoadLibraryW(L"iphlpapi.dll")?GetModuleHandleW(L"nsi.dll"):NULL;}
/* Wine's own parts of Windows are the ones that this is made for. */
static BOOL under_wine(void){return GetProcAddress(GetModuleHandleW(L"ntdll.dll"),"wine_get_version")!=NULL;}
#endif
