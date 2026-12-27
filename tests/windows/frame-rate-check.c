/* Runs windows/frame-rate.c against the model of the client's pacer in
 * frame-pacer.h and prints what the model's world and clock saw.
 *
 *   frame-rate-check.exe <shared file, or - for none> <case> */
#define COBJMACROS
#include "frame-pacer.h"
#include <d3d8.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static Frame stranger={.step=2,.limited=2,.divisor=2};
static const float other __asm__("model_other") __attribute__((used))=59.0f;
extern void pacer_end_other(void) __asm__("model_end_other");
extern uint8_t spare[] __asm__("model_spare");
extern void probe(void) __asm__("model_probe");
typedef struct {
    uint32_t eax,ebx,ecx,edx,edi,ebp,esi,flags;
    double stack[3];uint16_t control,status;uint32_t mxcsr;float vector[8][4];
} Registers;
_Static_assert(offsetof(Registers,stack)==32&&offsetof(Registers,control)==56&&offsetof(Registers,mxcsr)==60&&offsetof(Registers,vector)==64,"layout");
static Registers before __asm__("model_before") __attribute__((used)),after __asm__("model_after") __attribute__((used));
static const float popped __asm__("model_popped") __attribute__((used))=2;
static uint32_t saved_stack __asm__("model_stack") __attribute__((used));
/* `model_end_other` is a pacer of an unknown shape. `model_spare` never runs and is
 * one byte away from a second pacer. */
__asm__(".text\n"
    "model_end_other:\n\tfstps 0x2c(%esi)\n\tflds model_sixty\n\t.byte 0xd8,0xb6,0x28,0,0,0\n\tfstps 0x3c(%esi)\n\tret\n"
    "model_spare:\n\t.byte 0xd9,0x5e,0x2d,0xd9,0x05\n\t.long model_sixty\n\t.byte 0xd8,0x76,0x28\n\tret\n"
    /* The floating point stack is set and read with ordinary loads and stores: FEX
     * does not give it back in the same order after FXRSTOR. */
    "model_probe:\n\tpushal\n\tmovl %esp,model_stack\n\tfninit\n\tfldcw model_before+56\n"
    "\tfldl model_before+32\n\tfldl model_before+40\n\tfldl model_before+48\n\tflds model_popped\n"
    "\tmovups model_before+64,%xmm0\n\tmovups model_before+80,%xmm1\n\tmovups model_before+96,%xmm2\n\tmovups model_before+112,%xmm3\n\tmovups model_before+128,%xmm4\n\tmovups model_before+144,%xmm5\n\tmovups model_before+160,%xmm6\n\tmovups model_before+176,%xmm7\n\tldmxcsr model_before+60\n"
    "\tpushl model_before+28\n\tpopfl\n\tmovl model_before,%eax\n\tmovl model_before+4,%ebx\n\tmovl model_before+8,%ecx\n"
    "\tmovl model_before+12,%edx\n\tmovl model_before+16,%edi\n\tmovl model_before+20,%ebp\n\tmovl model_before+24,%esi\n"
    "\tcall model_end\n"
    "\tmovl %eax,model_after\n\tmovl %ebx,model_after+4\n\tmovl %ecx,model_after+8\n\tmovl %edx,model_after+12\n"
    "\tmovl %edi,model_after+16\n\tmovl %ebp,model_after+20\n\tmovl %esi,model_after+24\n\tpushfl\n\tpopl model_after+28\n"
    "\tfnstsw model_after+58\n\tfnstcw model_after+56\n\tfstpl model_after+48\n\tfstpl model_after+40\n\tfstpl model_after+32\n"
    "\tmovups %xmm0,model_after+64\n\tmovups %xmm1,model_after+80\n\tmovups %xmm2,model_after+96\n\tmovups %xmm3,model_after+112\n\tmovups %xmm4,model_after+128\n\tmovups %xmm5,model_after+144\n\tmovups %xmm6,model_after+160\n\tmovups %xmm7,model_after+176\n\tstmxcsr model_after+60\n"
    "\tfninit\n\tcld\n\tmovl model_stack,%esp\n\tpopal\n\tret\n");

/* The launcher's fields in the shared report. */
static volatile uint32_t *shared;
enum {MODE=4,HEAT,FRAME_NS,STEER,STATE=10,UNAVAILABLE,TARGET,HOLD};
static HMODULE control;
static BOOL attach(const char *path){
    if(!strcmp(path,"-"))return FALSE;
    SetEnvironmentVariableA("LSB_FRAME_RATE",path);
    HANDLE file=CreateFileA(path,GENERIC_READ|GENERIC_WRITE,FILE_SHARE_READ|FILE_SHARE_WRITE,NULL,OPEN_EXISTING,0,NULL);
    HANDLE map=file==INVALID_HANDLE_VALUE?NULL:CreateFileMappingA(file,NULL,PAGE_READWRITE,0,0,NULL);
    shared=map?MapViewOfFile(map,FILE_MAP_ALL_ACCESS,0,0,0):NULL;
    control=LoadLibraryA("frame-rate.dll");
    void (WINAPI *start)(HMODULE)=control?(void*)GetProcAddress(control,"LsbFrameRateModules"):NULL;
    if(!shared||!start){printf("LSB_RATE control not loaded\n");ExitProcess(4);}
    start(GetModuleHandleA(NULL));return TRUE;
}
typedef struct {double seconds,cost,stall;int mode,heat,world;} Phase;
static void run(const Phase *phases,unsigned count,unsigned skip){
    for(unsigned n=0;n<count;n++){
        const Phase *p=&phases[n];
        if(shared){if(p->mode>=0)shared[MODE]=(uint32_t)p->mode;shared[HEAT]=(uint32_t)p->heat;}
        character=(uint32_t)p->world;
        double start=now_ms(),second=start,measured=0,begun=0,previous=0,longest=0,shortest=1e9;double moved=0;unsigned frames=0,seen=0;
        while(now_ms()-start<p->seconds*1000){
            burn(p->cost);
            if(p->stall&&now_ms()-second>=1000){second=now_ms();burn(p->stall);}
            pace(object_pointer);
            double t=now_ms();
            /* The first frames belong to the change itself. */
            if(++seen==skip){begun=previous=t;moved=0;frames=0;}
            else if(seen>skip){double d=t-previous;previous=t;if(d>longest)longest=d;if(d<shortest)shortest=d;moved+=step_of(object_pointer);frames++;}
        }
        measured=previous-begun;
        printf("LSB_RATE phase=%u fps=%.2f world=%.4f shortest=%.2f longest=%.2f step=%.0f divisor=%u target=%u hold=%u\n",n,
            frames*1000/measured,moved*1000/60/measured,shortest,longest,(double)object_pointer->step,(unsigned)object_pointer->divisor,
            shared?(unsigned)shared[TARGET]:0,shared?(unsigned)shared[HOLD]:0);
        fflush(stdout);
    }
}
#define RUN(...) do{static const Phase phases[]={__VA_ARGS__};run(phases,sizeof(phases)/sizeof(*phases),12);}while(0)

/* Every register, the flags and the whole floating point state, first with the
 * original instruction and then with the call in its place. */
static int same_state(const char *path){
    uint32_t errors=0;
    before=(Registers){0x10203040,0x50607080,0x90a0b0c0,0xd0e0f001,0x12345678,0x9abcdef0,(uint32_t)&paced,
        0x08d7, /* carry, parity, zero, sign, overflow */
        {1.5,-2.5,3.14159265358979},0x027f,0,0x7f80,{{0}}}; /* 53 bits; SSE rounds toward zero */
    for(unsigned i=0;i<32;i++)before.vector[i/4][i%4]=(float)i*1.25f-7;
    probe();Registers plain=after;
    if(memcmp(plain.stack,before.stack,sizeof(plain.stack))||memcmp(plain.vector,before.vector,sizeof(plain.vector))||plain.mxcsr!=before.mxcsr||plain.control!=before.control){
        printf("LSB_RATE the probe itself changes the state\n");return 5;
    }
    if(!attach(path))return 4;
    shared[MODE]=1;paced.divisor=2;paced.step=paced.limited=2;
    for(unsigned round=0;round<3;round++){
        burn(3);paced.step=paced.limited=2;probe();
        const uint32_t *a=(const uint32_t*)(const void*)&plain,*b=(const uint32_t*)(const void*)&after;
        for(unsigned i=0;i<sizeof(plain)/4;i++)if(a[i]!=b[i]){errors++;printf("LSB_RATE state word %u changed %08lx %08lx\n",i,(unsigned long)a[i],(unsigned long)b[i]);}
    }
    printf("LSB_RATE state errors=%u divisor=%u rate=%.2f\n",(unsigned)errors,(unsigned)paced.divisor,(double)paced.rate);
    return errors||paced.divisor?5:0;
}

/* Work handed to a second thread and polled with Sleep(1), as the client does. */
static volatile LONG handed,finished;static HANDLE wake;
static DWORD WINAPI worker(void *unused){(void)unused;for(;;){WaitForSingleObject(wake,INFINITE);if(handed<0)return 0;burn(handed/1000.0);InterlockedExchange(&finished,1);}}
static void poll_worker(LONG us){handed=us;finished=0;SetEvent(wake);while(!finished)Sleep(1);}
static void waits(void){
    wake=CreateEventW(NULL,FALSE,FALSE,NULL);HANDLE thread=CreateThread(NULL,0,worker,NULL,0,NULL);
    static const LONG work[]={50,400,30000};
    for(unsigned w=0;w<3;w++){
        double total=0;unsigned rounds=w==2?20:120;
        for(unsigned n=0;n<rounds;n++){burn(1);double t=now_ms();poll_worker(work[w]);total+=now_ms()-t;pace(&paced);}
        printf("LSB_RATE worker_us=%ld waited_us=%.0f\n",work[w],total*1000/rounds);fflush(stdout);
    }
    handed=-1;SetEvent(wake);WaitForSingleObject(thread,1000);
}
/* Paced frames on a real Direct3D 8 device. Each has a colour of its own, so that
 * the far end of the display path can tell which ones arrived. */
static LRESULT CALLBACK window_messages(HWND w,UINT m,WPARAM a,LPARAM b){return DefWindowProcA(w,m,a,b);}
static int screen(double seconds){
    HMODULE library=LoadLibraryA("d3d8.dll");
    IDirect3D8 *(WINAPI *create)(UINT)=library?(void*)GetProcAddress(library,"Direct3DCreate8"):NULL;
    WNDCLASSA kind={.lpfnWndProc=window_messages,.hInstance=GetModuleHandleA(NULL),.lpszClassName="LsbPacedFrames"};RegisterClassA(&kind);
    HWND window=CreateWindowA("LsbPacedFrames","Paced frames",WS_POPUP|WS_VISIBLE,0,0,1280,720,NULL,NULL,kind.hInstance,NULL);
    IDirect3D8 *d3d=create?create(D3D_SDK_VERSION):NULL;IDirect3DDevice8 *device=NULL;D3DDISPLAYMODE mode;
    if(!window||!d3d||FAILED(IDirect3D8_GetAdapterDisplayMode(d3d,0,&mode))){printf("LSB_RATE no display\n");return 6;}
    D3DPRESENT_PARAMETERS p={.BackBufferWidth=1280,.BackBufferHeight=720,.BackBufferFormat=mode.Format,.BackBufferCount=1,.SwapEffect=D3DSWAPEFFECT_DISCARD,.hDeviceWindow=window,.Windowed=TRUE};
    HRESULT hr=IDirect3D8_CreateDevice(d3d,0,D3DDEVTYPE_HAL,window,D3DCREATE_HARDWARE_VERTEXPROCESSING,&p,&device);
    if(FAILED(hr))hr=IDirect3D8_CreateDevice(d3d,0,D3DDEVTYPE_HAL,window,D3DCREATE_SOFTWARE_VERTEXPROCESSING,&p,&device);
    if(FAILED(hr)){printf("LSB_RATE device %08lx\n",(unsigned long)hr);return 7;}
    double start=now_ms(),begun=0,last=0,longest=0;unsigned frames=0,late=0;
    while(now_ms()-start<seconds*1000){
        MSG m;while(PeekMessageA(&m,NULL,0,0,PM_REMOVE))DispatchMessageA(&m);
        burn(4);IDirect3DDevice8_Clear(device,0,NULL,D3DCLEAR_TARGET,0xff400000u+frames,1,0);
        if(FAILED(IDirect3DDevice8_Present(device,NULL,NULL,NULL,NULL)))return 8;
        pace(object_pointer);double now=now_ms();
        if(++frames==60)begun=now;else if(frames>60){if(now-last>longest)longest=now-last;if(now-last>25)late++;}
        last=now;
    }
    printf("LSB_RATE screen frames=%u fps=%.2f longest=%.1f late=%u\n",frames,(frames-60)*1000/(last-begun),longest,late);
    IDirect3DDevice8_Release(device);IDirect3D8_Release(d3d);DestroyWindow(window);return 0;
}
static void poke(uint8_t *at,uint8_t value){DWORD old;VirtualProtect(at,1,PAGE_EXECUTE_READWRITE,&old);*at=value;VirtualProtect(at,1,old,&old);FlushInstructionCache(GetCurrentProcess(),at,1);}

/* An error that a program expects, one that is none, and then the real one, four calls deep. */
static EXCEPTION_DISPOSITION NTAPI go_on(EXCEPTION_RECORD *r,void *f,CONTEXT *c,void *d){(void)r;(void)f;(void)c;(void)d;return ExceptionContinueExecution;}
static __attribute__((noinline)) int fail(volatile int *at){*at=7;return *at+1;}
static __attribute__((noinline)) int deeper(volatile int *at){int n=fail(at);return n*3;}
static int (*volatile through)(volatile int *)=deeper;
static __attribute__((noinline)) int deep(volatile int *at){int n=through(at);return n+5;}
static int crash(void){
    int expected=IsBadReadPtr((void*)16,4);
    struct {void *previous,*handler;} frame={NULL,(void*)go_on};
    __asm__ volatile("movl %%fs:0,%0":"=r"(frame.previous));__asm__ volatile("movl %0,%%fs:0"::"r"(&frame):"memory");
    RaiseException(0xe06d7363,0,0,NULL);
    __asm__ volatile("movl %0,%%fs:0"::"r"(frame.previous):"memory");
    printf("LSB_RATE crash expected=%d noted=%u at=%lx\n",expected,(unsigned)shared[45240/4],(unsigned long)((uintptr_t)fail-(uintptr_t)GetModuleHandleA(NULL)));fflush(stdout);
    SetErrorMode(SEM_FAILCRITICALERRORS|SEM_NOGPFAULTERRORBOX);
    return deep((volatile int*)8);
}

int wmain(int argc,WCHAR **wide){
    static char argv[3][MAX_PATH];
    if(argc!=3)return 2;
    for(int n=1;n<3;n++)if(!WideCharToMultiByte(CP_ACP,0,wide[n],-1,argv[n],MAX_PATH,NULL,NULL))return 2;
    timeBeginPeriod(1); /* as the client does; it only matters on real Windows */
    const char *path=argv[1],*what=argv[2];
    if(!strcmp(what,"state"))return same_state(path);
    /* What the DLL must refuse. The model's own pacing keeps working in each case. */
    if(!strcmp(what,"no-pacer")){pacer=pacer_end_other;poke((uint8_t*)(uintptr_t)pacer_end+2,0x2d);}
    else if(!strcmp(what,"two-pacers"))poke(spare+2,0x2c);
    else if(!strcmp(what,"constant")){uint32_t a=(uint32_t)&other;for(unsigned i=0;i<4;i++)poke((uint8_t*)(uintptr_t)pacer_end+5+i,(uint8_t)(a>>i*8));}
    else if(!strcmp(what,"no-divisor"))poke(divisor_code+1,0xed);
    if(!strcmp(what,"old")){paced.divisor=1;RUN({3,4,0,-1,0,1},{3,20,0,-1,0,1},{3,25,0,-1,0,1});return 0;} /* the client at a plain 60 */
    attach(path);
    if(!strcmp(what,"screen")){shared[MODE]=1;return screen(10);}
    if(!strcmp(what,"crash"))return crash();
    if(!strcmp(what,"stranger")){ /* the pacer works on another object than the frame rate setting */
        double t=now_ms();unsigned n=0;while(now_ms()-t<22000&&!shared[UNAVAILABLE]){burn(1);pace(&stranger);n++;}
        printf("LSB_RATE refused=%u after=%u divisor=%u step=%.0f\n",(unsigned)shared[UNAVAILABLE],n,(unsigned)stranger.divisor,(double)stranger.step);return 0;
    }
    if(!strcmp(what,"no-pacer")||!strcmp(what,"two-pacers")||!strcmp(what,"constant")||!strcmp(what,"no-divisor")){
        RUN({2,4,0,1,0,1});printf("LSB_RATE refused=%u divisor=%u\n",(unsigned)shared[UNAVAILABLE],(unsigned)paced.divisor);return 0;
    }
    if(!strcmp(what,"60"))RUN({3,4,0,1,0,1},{3,20,0,1,0,1},{3,25,0,1,0,1},{4,8,60,1,0,1},{3,40,0,1,0,1});
    else if(!strcmp(what,"auto"))RUN({6,4,0,2,0,1},{12,27,0,2,0,1},{17,4,0,2,0,1});
    else if(!strcmp(what,"heat"))RUN({5,4,0,2,0,1},{4,4,0,2,1,1},{15,4,0,2,0,1});
    else if(!strcmp(what,"switch"))RUN({3,4,0,1,0,0},{3,4,0,1,0,1},{3,4,0,0,0,1},{3,4,0,1,0,1});
    else if(!strcmp(what,"waits")){shared[MODE]=1;waits();}
    else return 2;
    printf("LSB_RATE done state=%u refused=%u\n",(unsigned)shared[STATE],(unsigned)shared[UNAVAILABLE]);
    return 0;
}
