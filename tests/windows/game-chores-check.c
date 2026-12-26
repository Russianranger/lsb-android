/* Checks windows/game-chores.h through frame-rate.dll.
 *
 *   game-chores-check.exe <shared file> <case>
 *
 * network, window, input, locks: slow stand-ins for Windows behind this
 * program's own import slots, so that every answer and every call can be counted.
 * client: Windows' real functions in the order and number that the client uses,
 * first without and then with the DLL's help.
 *
 * Built twice. The input check calls a wait that the lock check must not contain:
 * a library that waits in other ways keeps its locks in the kernel. */
#define COBJMACROS
#include <winsock2.h>
#include "../../windows/game-modules.h"
#include <iphlpapi.h>
#define DIRECTINPUT_VERSION 0x0800
#include <dinput.h>
#include <winioctl.h>
#include <stdio.h>
#include <stdlib.h>

static void game_failed(void){printf("LSB_CHORES slot failed\n");}
static void game_ready(HMODULE main,HMODULE core,HMODULE entry){(void)main;(void)core;(void)entry;}
static double now_ms(void){static double rate;LARGE_INTEGER n;if(!rate){QueryPerformanceFrequency(&n);rate=(double)n.QuadPart;}QueryPerformanceCounter(&n);return (double)n.QuadPart*1000/rate;}
static void burn(double ms){double end=now_ms()+ms;while(now_ms()<end){}}

static const char *wanted;static void *stand_in;static unsigned replaced;
static BOOL put(void **target,const char *dll,const char *name,uint32_t ordinal,unsigned module){
    (void)dll;(void)ordinal;(void)module;
    if(!name||strcmp(name,wanted))return FALSE;
    replaced++;return redirect(target,stand_in);
}
static void replace(const char *name,void *with){
    wanted=name;stand_in=with;replaced=0;imports(GetModuleHandleW(NULL),0,put);
    if(replaced!=1){printf("LSB_CHORES %s has %u slots\n",name,replaced);ExitProcess(6);}
}
/* The shared file is the launcher's; the DLL maps it. This program only makes sure that it is there. */
static HMODULE control;static void (WINAPI *help)(HMODULE,HMODULE,HMODULE,HMODULE,DWORD);static void (WINAPI *publish)(void);
static void load(const char *path){
    SetEnvironmentVariableA("LSB_FRAME_RATE",path);
    if(!map_shared(L"LSB_FRAME_RATE",45240)){printf("LSB_CHORES no shared file\n");ExitProcess(3);}
    control=LoadLibraryA("frame-rate.dll");
    help=control?(void*)GetProcAddress(control,"LsbFrameRateChores"):NULL;publish=control?(void*)GetProcAddress(control,"LsbFrameRatePublish"):NULL;
    if(!help||!publish){printf("LSB_CHORES control not loaded\n");ExitProcess(4);}
}

/* ---- Network ---- */
static DWORD game;static volatile LONG on_game,on_helper,echoes;static DWORD network_start;
static BOOL WINAPI slow_control(HANDLE device,DWORD code,void *in,DWORD length,void *out,DWORD size,DWORD *got,OVERLAPPED *o){
    (void)device;(void)o;
    InterlockedIncrement(GetCurrentThreadId()==game?&on_game:&on_helper);
    if(code==CTL_CODE(FILE_DEVICE_NETWORK,0x403,METHOD_BUFFERED,FILE_ANY_ACCESS))InterlockedIncrement(&echoes);
    Sleep(40);
    DWORD kind=*(DWORD*)in,now=(GetTickCount()-network_start)/100;
    if(kind==3){*got=0;SetLastError(ERROR_NOT_SUPPORTED);return FALSE;}
    for(DWORD n=0;n+4<=size;n+=4)*(DWORD*)(void*)((BYTE*)out+n)=kind<<24|now;
    *got=size;(void)length;
    if(kind==2){SetLastError(ERROR_MORE_DATA);return FALSE;}
    SetLastError(0);return TRUE;
}
static BOOL ask(DWORD code,DWORD kind,DWORD *out,DWORD size,DWORD *got){
    DWORD question[8]={kind,1,2,3,4,5,6,7};
    return DeviceIoControl((HANDLE)0x1234,CTL_CODE(FILE_DEVICE_NETWORK,code,METHOD_BUFFERED,FILE_ANY_ACCESS),question,sizeof(question),out,size,got,NULL);
}
static int network(void){
    static DWORD table[30000],second[30000];DWORD got,again;unsigned errors=0;
    game=GetCurrentThreadId();network_start=GetTickCount();
    replace("DeviceIoControl",(void*)slow_control);help(NULL,NULL,NULL,GetModuleHandleW(NULL),1000);
    for(unsigned round=0;round<24;round++){
        double t=now_ms();LONG before=on_game;
        if(!ask(0x400,1,table,sizeof(table),&got)||got!=sizeof(table)||!ask(0x400,1,second,sizeof(second),&again)||again!=got||memcmp(table,second,sizeof(table)))errors++;
        /* An answer that does not fit, and a refusal, come back with the same error. */
        SetLastError(77);if(ask(0x401,2,second,64,&got)||GetLastError()!=ERROR_MORE_DATA||got!=64||second[0]>>24!=2)errors++;
        SetLastError(77);if(ask(0x402,3,second,64,&got)||GetLastError()!=ERROR_NOT_SUPPORTED)errors++;
        double spent=now_ms()-t;DWORD age=(GetTickCount()-network_start)/100-(table[0]&0xffffff);
        printf("LSB_CHORES network round=%u ms=%.1f asked=%ld age_ms=%lu kind=%lu\n",round,spent,(long)(on_game-before),(unsigned long)age*100,(unsigned long)(table[0]>>24));fflush(stdout);
        Sleep(300);
    }
    LONG before=echoes;for(unsigned n=0;n<6;n++)ask(0x403,1,second,64,&got);
    LONG counted=echoes-before;before=on_game;
    static DWORD large[70000];for(unsigned n=0;n<6;n++)ask(0x400,1,large,sizeof(large),&got); /* more than is kept */
    printf("LSB_CHORES network errors=%u echoes=%ld large=%ld helper=%ld\n",errors,(long)counted,(long)(on_game-before),(long)on_helper);
    return errors!=0;
}

/* ---- Window ---- */
static volatile LONG slow_asked,quick_asked;
static int WINAPI slow_metric(int index){if(index==SM_CYCAPTION){InterlockedIncrement(&slow_asked);burn(2);return 26;}InterlockedIncrement(&quick_asked);return 1000+index;}
static int window(void){
    replace("GetSystemMetrics",(void*)slow_metric);help(GetModuleHandleW(NULL),NULL,NULL,NULL,0);
    unsigned errors=0;for(unsigned n=0;n<200;n++)errors+=(GetSystemMetrics(SM_CYCAPTION)!=26)+(GetSystemMetrics(SM_CXSCREEN)!=1000);
    printf("LSB_CHORES window errors=%u slow=%ld quick=%ld\n",errors,(long)slow_asked,(long)quick_asked);return errors!=0;
}

#ifdef LSB_INPUT_CHECK
/* ---- Input ---- */
static volatile LONG looked,collected,others;
static BOOL WINAPI fake_message(MSG *m,HWND w,UINT a,UINT b,UINT c){(void)m;(void)w;(void)a;(void)b;(void)c;looked++;return FALSE;}
static DWORD WINAPI fake_events(DWORD count,const HANDLE *h,DWORD ms,DWORD mask,DWORD flags){(void)h;(void)mask;if(count||ms||flags)others++;else collected++;return WAIT_TIMEOUT;}
static int input(void){
    replace("PeekMessageA",(void*)fake_message);replace("MsgWaitForMultipleObjectsEx",(void*)fake_events);
    help(GetModuleHandleW(NULL),NULL,GetModuleHandleW(NULL),NULL,0);
    MSG m;HANDLE self=GetCurrentProcess();unsigned errors=0;
#define COLLECT() errors+=MsgWaitForMultipleObjectsEx(0,NULL,0,QS_ALLINPUT,0)!=WAIT_TIMEOUT
    COLLECT();LONG first=collected;                       /* nothing has collected input yet: asks */
    for(unsigned n=0;n<50;n++){PeekMessageA(&m,NULL,0,0,PM_REMOVE);COLLECT();COLLECT();Sleep(1);}
    LONG frames=collected;                                /* all left out */
    for(unsigned n=0;n<5;n++){burn(6);COLLECT();COLLECT();} /* long ago: asks once */
    LONG late=collected;
    MsgWaitForMultipleObjectsEx(1,&self,0,QS_ALLINPUT,0);MsgWaitForMultipleObjectsEx(0,NULL,1,QS_ALLINPUT,0);MsgWaitForMultipleObjectsEx(0,NULL,0,QS_ALLINPUT,MWMO_INPUTAVAILABLE);
    printf("LSB_CHORES input errors=%u first=%ld frames=%ld late=%ld real_waits=%ld looked=%ld\n",errors,(long)first,(long)(frames-first),(long)(late-frames),(long)others,(long)looked);return errors!=0;
}

#endif
/* ---- Locks ---- */
static HANDLE lock;static const char *second_handle;static volatile LONG inside,overlaps,wrong,rival_done,go;static unsigned total;
static void guarded(HANDLE handle,unsigned spin){
    if(WaitForSingleObject(handle,INFINITE)!=WAIT_OBJECT_0)InterlockedIncrement(&wrong);
    if(InterlockedIncrement(&inside)!=1)InterlockedIncrement(&overlaps);
    total++;for(volatile unsigned n=0;n<spin;n++){}
    InterlockedDecrement(&inside);
    if(!ReleaseMutex(handle))InterlockedIncrement(&wrong);
}
static DWORD WINAPI rival(void *start){
    while(!go){}
    for(volatile unsigned n=0;n<(unsigned)(uintptr_t)start;n++){}
    HANDLE mine=second_handle?CreateMutexA(NULL,FALSE,second_handle):lock;
    for(unsigned n=0;n<40;n++)guarded(mine,200);
    if(second_handle)CloseHandle(mine);
    InterlockedExchange(&rival_done,1);return 0;
}
/* Asks the kernel itself, past the import slots, from another thread. */
static DWORD (WINAPI *kernel_wait)(HANDLE,DWORD);static BOOL (WINAPI *kernel_release)(HANDLE);
static HANDLE (WINAPI *kernel_open)(DWORD,BOOL,const char*);
static DWORD WINAPI outsider(void *handle){DWORD r=kernel_wait(handle,60);if(r==WAIT_OBJECT_0)kernel_release(handle);return r;}
static DWORD from_outside(HANDLE handle){
    DWORD answer=WAIT_FAILED;HANDLE thread=CreateThread(NULL,0,outsider,handle,0,NULL);
    WaitForSingleObject(thread,INFINITE);GetExitCodeThread(thread,&answer);CloseHandle(thread);return answer;
}
static void use(HANDLE handle,unsigned times){for(unsigned n=0;n<times;n++){if(WaitForSingleObject(handle,100))wrong++;if(!ReleaseMutex(handle))wrong++;}}
static DWORD while_held(HANDLE handle){WaitForSingleObject(handle,100);DWORD seen=from_outside(handle);ReleaseMutex(handle);return seen;}
static int locks(void){
    HMODULE k=GetModuleHandleW(L"kernel32.dll");kernel_wait=(void*)GetProcAddress(k,"WaitForSingleObject");
    kernel_release=(void*)GetProcAddress(k,"ReleaseMutex");kernel_open=(void*)GetProcAddress(k,"OpenMutexA");
    help(NULL,GetModuleHandleW(NULL),NULL,NULL,0);
    unsigned rounds=80;double alone=0,kernel=0;DWORD quick=0,shared=0;
    for(unsigned r=0;r<rounds;r++){
        /* The library's locks have names. In every second round the other thread opens the lock by its name. */
        second_handle=r&1?"LsbChoresLock":NULL;
        lock=CreateMutexA(NULL,FALSE,second_handle);inside=rival_done=go=0;total=0;
        double t=now_ms();for(unsigned n=0;n<400;n++)guarded(lock,0);
        if(!r)kernel=now_ms()-t;
        /* By now the kernel is left out. Nested use, as the library does it. */
        t=now_ms();
        for(unsigned n=0;n<1000;n++){if(WaitForSingleObject(lock,INFINITE)||WaitForSingleObject(lock,0))wrong++;total++;if(!ReleaseMutex(lock)||!ReleaseMutex(lock))wrong++;}
        alone+=now_ms()-t;
        if(!r)quick=while_held(lock);
        /* A second thread wants the lock while this one keeps using it, for longer at first than a trip to the kernel takes. */
        HANDLE thread=CreateThread(NULL,0,rival,(void*)(uintptr_t)(r*37),0,NULL);
        go=1;unsigned n=0;while(!rival_done||n<200){guarded(lock,n<10?300000:n%7*50);n++;}
        WaitForSingleObject(thread,INFINITE);CloseHandle(thread);
        if(total!=400+1000+n+40)InterlockedIncrement(&overlaps); /* a count was lost */
        if(!r)shared=while_held(lock);
        CloseHandle(lock);
    }
    /* A closed lock's number may come back as something that is not a lock. */
    HANDLE event=CreateEventW(NULL,TRUE,FALSE,NULL);DWORD empty=WaitForSingleObject(event,5);SetEvent(event);DWORD set=WaitForSingleObject(event,5);
    if(empty!=WAIT_TIMEOUT||set!=WAIT_OBJECT_0||ReleaseMutex(event))wrong++;
    CloseHandle(event);
    /* Another program opens one: a second later at most, the kernel has it again. */
    HANDLE one=CreateMutexA(NULL,FALSE,"LsbChoresNamed");use(one,700);DWORD named=while_held(one);
    HANDLE other=kernel_open(SYNCHRONIZE,FALSE,"LsbChoresNamed");Sleep(1100);DWORD opened=while_held(one);
    if(ReleaseMutex(one)||GetLastError()!=ERROR_NOT_OWNER||!other)wrong++;
    CloseHandle(other);CloseHandle(one);
    /* Another program has had it from the start: always the kernel's. */
    one=CreateMutexA(NULL,FALSE,"LsbChoresOpen");other=kernel_open(SYNCHRONIZE,FALSE,"LsbChoresOpen");use(one,700);DWORD open=while_held(one);
    CloseHandle(other);CloseHandle(one);
    /* This thread opens its own lock once more while it holds it: held in the kernel at once, and until it lets go. */
    one=CreateMutexA(NULL,FALSE,"LsbChoresTwice");use(one,700);WaitForSingleObject(one,100);WaitForSingleObject(one,100);
    other=CreateMutexA(NULL,FALSE,"LsbChoresTwice");DWORD twice=from_outside(other);
    if(!ReleaseMutex(one)||from_outside(other)!=WAIT_TIMEOUT||!ReleaseMutex(one)||ReleaseMutex(one)||from_outside(other)!=WAIT_OBJECT_0)wrong++;
    CloseHandle(other);CloseHandle(one);
    printf("LSB_CHORES locks rounds=%u overlaps=%ld wrong=%ld left_out=%lu shared=%lu named=%lu opened=%lu open=%lu twice=%lu kernel_us=%.3f alone_us=%.3f\n",rounds,(long)overlaps,(long)wrong,
        (unsigned long)quick,(unsigned long)shared,(unsigned long)named,(unsigned long)opened,(unsigned long)open,(unsigned long)twice,kernel*1000/400,alone*1000/(rounds*2000.0));
    return overlaps||wrong||quick!=WAIT_OBJECT_0||shared!=WAIT_TIMEOUT||named!=WAIT_OBJECT_0||opened!=WAIT_TIMEOUT||open!=WAIT_TIMEOUT||twice!=WAIT_TIMEOUT;
}

/* ---- Client ---- */
typedef struct {double network,longest,metric,input,locks;} Cost;
static IDirectInputDevice8A *keyboard;static DWORD (WINAPI *if_table)(MIB_IFTABLE*,ULONG*,BOOL);
static DWORD (WINAPI *ip_numbers)(MIB_IPSTATS*);static DWORD (WINAPI *tcp_numbers)(MIB_TCPSTATS*);static DWORD (WINAPI *udp_numbers)(MIB_UDPSTATS*);
static DWORD interfaces;static HANDLE own[4];
static void look_at_network(void){
    ULONG size=0;if_table(NULL,&size,FALSE);MIB_IFTABLE *table=malloc(size+8);table->dwNumEntries=0;
    if(!if_table(table,&size,FALSE)&&(!interfaces||interfaces!=table->dwNumEntries)){interfaces=table->dwNumEntries;printf("LSB_CHORES interfaces=%lu\n",(unsigned long)interfaces);}
    free(table);MIB_IPSTATS ip;MIB_TCPSTATS tcp;MIB_UDPSTATS udp;ip_numbers(&ip);tcp_numbers(&tcp);udp_numbers(&udp);
}
static Cost play(unsigned seconds,unsigned skip){
    Cost c={0};unsigned frames=0,looks=0;
    for(unsigned s=0;s<seconds;s++)for(unsigned f=0;f<30;f++){
        double t=now_ms(),u;BOOL count=s>=skip;MSG m;BYTE keys[256];
        while(PeekMessageA(&m,NULL,0,0,PM_REMOVE))DispatchMessageA(&m);
        t=now_ms();DWORD items=8;DIDEVICEOBJECTDATA data[8];
        if(keyboard){IDirectInputDevice8_GetDeviceState(keyboard,sizeof(keys),keys);IDirectInputDevice8_GetDeviceData(keyboard,sizeof(*data),data,&items,0);}
        u=now_ms();if(count)c.input+=u-t;
        t=now_ms();if(f&1)GetSystemMetrics(SM_CYCAPTION);u=now_ms();if(count)c.metric+=u-t;
        t=now_ms();for(unsigned n=0;n<10;n++){WaitForSingleObject(own[n&3],INFINITE);ReleaseMutex(own[n&3]);}
        u=now_ms();if(count)c.locks+=u-t;
        if(!f){t=now_ms();look_at_network();u=now_ms();if(count){c.network+=u-t;looks++;if(u-t>c.longest)c.longest=u-t;}}
        if(count)frames++;
        Sleep(30);
    }
    c.network/=looks;c.input/=frames;c.metric/=frames;c.locks/=frames;return c;
}
static void show(const char *when,Cost c){
    printf("LSB_CHORES client %s network_ms=%.3f longest_ms=%.3f input_ms=%.3f window_ms=%.3f locks_ms=%.3f\n",when,c.network,c.longest,c.input,c.metric,c.locks);fflush(stdout);
}
static LRESULT CALLBACK messages(HWND w,UINT m,WPARAM a,LPARAM b){return DefWindowProcA(w,m,a,b);}
static int client(void){
    HMODULE ip=LoadLibraryA("iphlpapi.dll"),di=LoadLibraryA("dinput8.dll");
    if_table=ip?(void*)GetProcAddress(ip,"GetIfTable"):NULL;ip_numbers=ip?(void*)GetProcAddress(ip,"GetIpStatistics"):NULL;
    tcp_numbers=ip?(void*)GetProcAddress(ip,"GetTcpStatistics"):NULL;udp_numbers=ip?(void*)GetProcAddress(ip,"GetUdpStatistics"):NULL;
    if(!if_table||!ip_numbers||!tcp_numbers||!udp_numbers)return 7;
    WNDCLASSA kind={.lpfnWndProc=messages,.hInstance=GetModuleHandleA(NULL),.lpszClassName="LsbChores"};RegisterClassA(&kind);
    HWND w=CreateWindowA("LsbChores","Chores",WS_POPUP|WS_VISIBLE,0,0,64,64,NULL,NULL,kind.hInstance,NULL);
    HRESULT (WINAPI *create)(HINSTANCE,DWORD,REFIID,void**,IUnknown*)=di?(void*)GetProcAddress(di,"DirectInput8Create"):NULL;
    static const GUID input8={0xbf798030,0x483a,0x4da2,{0xaa,0x99,0x5d,0x64,0xed,0x36,0x97,0x00}},system_keyboard={0x6f1d2b61,0xd5a0,0x11cf,{0xbf,0xc7,0x44,0x45,0x53,0x54,0,0}};
    IDirectInput8A *input=NULL;DIPROPDWORD room={{sizeof(room),sizeof(room.diph),0,DIPH_DEVICE},32};
    if(create&&SUCCEEDED(create(kind.hInstance,DIRECTINPUT_VERSION,&input8,(void**)&input,NULL))&&SUCCEEDED(IDirectInput8_CreateDevice(input,&system_keyboard,&keyboard,NULL))){
        IDirectInputDevice8_SetDataFormat(keyboard,&c_dfDIKeyboard);IDirectInputDevice8_SetCooperativeLevel(keyboard,w,DISCL_BACKGROUND|DISCL_NONEXCLUSIVE);
        IDirectInputDevice8_SetProperty(keyboard,DIPROP_BUFFERSIZE,&room.diph);IDirectInputDevice8_Acquire(keyboard);
    }
    for(unsigned n=0;n<4;n++)own[n]=CreateMutexA(NULL,FALSE,NULL);
    look_at_network();show("alone",play(5,1));
    help(GetModuleHandleW(NULL),GetModuleHandleW(NULL),di,GetModuleHandleW(L"nsi.dll"),3000);
    show("helped",play(16,8));
    return 0;
}

int wmain(int argc,WCHAR **wide){
    static char argv[3][MAX_PATH];
    if(argc!=3)return 2;
    for(int n=1;n<3;n++)if(!WideCharToMultiByte(CP_ACP,0,wide[n],-1,argv[n],MAX_PATH,NULL,NULL))return 2;
    timeBeginPeriod(1);load(argv[1]);
    const char *what=argv[2];
    int result=!strcmp(what,"network")?network():!strcmp(what,"window")?window():!strcmp(what,"locks")?locks():!strcmp(what,"client")?client():2;
#ifdef LSB_INPUT_CHECK
    if(!strcmp(what,"input"))result=input();
#endif
    publish();return result;
}
