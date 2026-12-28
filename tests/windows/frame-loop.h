/* App-owned model of a game's frame loop for the stall profiler tests: a paced
 * loop on a fake Direct3D 8 device, and one slow step about once a second,
 * checked once per frame. Nothing here comes from the game. */
#ifndef LSB_FRAME_LOOP_H
#define LSB_FRAME_LOOP_H
#include <windows.h>
#include <d3d8.h>
#include <stddef.h>
#include <stdint.h>

static HRESULT WINAPI loop_unused(void){return E_NOTIMPL;}
static ULONG WINAPI loop_reference(IUnknown *self){(void)self;return 1;}
static unsigned loop_presents;
static HRESULT WINAPI loop_present(IDirect3DDevice8 *self,const RECT *a,const RECT *b,HWND w,const RGNDATA *d){
    (void)a;(void)b;(void)w;(void)d;if(!self)return E_POINTER;loop_presents++;SetLastError(77);return D3D_OK;
}
#define LOOP_AT(type,member) (offsetof(type,member)/sizeof(void*))
/* Read-only tables, as a compiler places them in a real Direct3D DLL. */
#pragma GCC diagnostic push
#pragma GCC diagnostic ignored "-Woverride-init"
static void *const loop_device_table[sizeof(IDirect3DDevice8Vtbl)/sizeof(void*)]={
    [0 ... sizeof(IDirect3DDevice8Vtbl)/sizeof(void*)-1]=loop_unused,
    [LOOP_AT(IDirect3DDevice8Vtbl,AddRef)]=loop_reference,[LOOP_AT(IDirect3DDevice8Vtbl,Release)]=loop_reference,
    [LOOP_AT(IDirect3DDevice8Vtbl,Present)]=loop_present};
static struct {void *const *table;} loop_device={loop_device_table};
static HRESULT WINAPI loop_create_device(IDirect3D8 *self,UINT a,D3DDEVTYPE t,HWND w,DWORD f,D3DPRESENT_PARAMETERS *p,IDirect3DDevice8 **out){
    (void)self;(void)a;(void)t;(void)w;(void)f;(void)p;*out=(IDirect3DDevice8*)&loop_device;return D3D_OK;
}
static void *const loop_d3d_table[sizeof(IDirect3D8Vtbl)/sizeof(void*)]={
    [0 ... sizeof(IDirect3D8Vtbl)/sizeof(void*)-1]=loop_unused,
    [LOOP_AT(IDirect3D8Vtbl,AddRef)]=loop_reference,[LOOP_AT(IDirect3D8Vtbl,Release)]=loop_reference,
    [LOOP_AT(IDirect3D8Vtbl,CreateDevice)]=loop_create_device};
#pragma GCC diagnostic pop
static struct {void *const *table;} loop_d3d={loop_d3d_table};
/* Found with GetProcAddress, like any function that a client looks up by name. */
__declspec(dllexport) IDirect3D8 *WINAPI Direct3DCreate8(UINT version){return version==D3D_SDK_VERSION?(IDirect3D8*)&loop_d3d:NULL;}

static double loop_now(void){
    LARGE_INTEGER f,n;QueryPerformanceFrequency(&f);QueryPerformanceCounter(&n);return (double)n.QuadPart*1000/(double)f.QuadPart;
}
static __attribute__((noinline)) void loop_burn(double ms){
    /* Busy in this module's own code: no measured call until it is over. */
    uint32_t low,high;__asm__ volatile("rdtsc":"=a"(low),"=d"(high));uint64_t start=(uint64_t)high<<32|low,now=start;
    static double rate;
    if(!rate){double t=loop_now();Sleep(100);__asm__ volatile("rdtsc":"=a"(low),"=d"(high));now=(uint64_t)high<<32|low;rate=(double)(now-start)/(loop_now()-t);start=now;}
    while((double)(now-start)<ms*rate){__asm__ volatile("rdtsc":"=a"(low),"=d"(high));now=(uint64_t)high<<32|low;}
}
/* A worker that the frame waits for with short sleeps, as the client does. It
 * is busy itself, or stuck in one Windows call: a read from an empty pipe that
 * a second thread fills 60 ms later. */
static volatile LONG loop_wanted,loop_done,loop_fill;
static HANDLE loop_read,loop_write;
static DWORD WINAPI loop_filler(void *unused){
    DWORD done;(void)unused;
    for(;;){if(InterlockedExchange(&loop_fill,0)){Sleep(60);WriteFile(loop_write,"x",1,&done,NULL);}Sleep(1);}
    return 0;
}
static DWORD WINAPI loop_worker(void *stuck){
    char byte;DWORD done;if(!stuck)loop_burn(1);
    for(;;){
        if(InterlockedExchange(&loop_wanted,0)){
            if(stuck){InterlockedExchange(&loop_fill,1);ReadFile(loop_read,&byte,1,&done,NULL);}else loop_burn(60);
            InterlockedExchange(&loop_done,1);
        }
        Sleep(1);
    }
    return 0;
}
/* kind: 'c' waits 60 ms in one Windows call, 'g' spends 60 ms in own code, 'w'
 * waits in many short sleeps for a busy worker, 's' for a stuck one, 'l' waits
 * 60 ms in a call that it looked up by name when it was loaded, and anything
 * else has no slow step. Returns the frames shown, or zero on failure. */
static DWORD (WINAPI *loop_looked_up)(HANDLE,DWORD,BOOL);
/* What belongs to the game stays as it is: a pointer, a number that only looks like
 * one, and such a number in the middle of the code. The client's code is writable
 * while it runs, so that is no protection. The copy does not look like an address. */
static uint32_t loop_number,loop_copy;
extern uint32_t loop_code __asm__("loop_code");
__asm__(".text\n.p2align 2\nloop_code:\n\t.long 0\n");
static __attribute__((unused)) void loop_loaded(void){
    DWORD old;loop_looked_up=(DWORD(WINAPI*)(HANDLE,DWORD,BOOL))(void*)GetProcAddress(GetModuleHandleA("kernel32.dll"),"WaitForSingleObjectEx");
    loop_number=(uint32_t)loop_looked_up;loop_copy=~loop_number;
    if(VirtualProtect(&loop_code,4,PAGE_EXECUTE_READWRITE,&old))loop_code=loop_number;
}
static BOOL loop_untouched(void){return (uint32_t)loop_looked_up==~loop_copy&&loop_number==~loop_copy&&loop_code==~loop_copy;}
static unsigned frame_loop(HMODULE self,int kind,double seconds){
    typedef IDirect3D8 *(WINAPI *Create)(UINT);
    Create create=(Create)(void*)GetProcAddress(self,"Direct3DCreate8");IDirect3D8 *d3d=create?create(D3D_SDK_VERSION):NULL;
    IDirect3DDevice8 *device=NULL;D3DPRESENT_PARAMETERS mode={0};HANDLE never=CreateEventA(NULL,TRUE,FALSE,NULL);
    /* Windows wakes sleepers every 15.6 ms unless a program asks for more. */
    HMODULE clock=LoadLibraryA("winmm.dll");UINT (WINAPI *finer)(UINT)=clock?(UINT(WINAPI*)(UINT))(void*)GetProcAddress(clock,"timeBeginPeriod"):NULL;
    if(finer)finer(1);
    if(!d3d||!never||FAILED(d3d->lpVtbl->CreateDevice(d3d,0,D3DDEVTYPE_HAL,NULL,0,&mode,&device))||!device)return 0;
    if(kind=='g')loop_burn(1);
    if(kind=='s'){if(!CreatePipe(&loop_read,&loop_write,NULL,0))return 0;CloseHandle(CreateThread(NULL,0,loop_filler,NULL,0,NULL));}
    if(kind=='w'||kind=='s')CloseHandle(CreateThread(NULL,0,loop_worker,(void*)(INT_PTR)(kind=='s'),0,NULL));
    double began=loop_now(),second=began;unsigned frames=0,first=loop_presents;
    /* A loading screen: one very long frame that must not count as a stall. */
    device->lpVtbl->Present(device,NULL,NULL,NULL,NULL);Sleep(700);
    while(loop_now()-began<seconds*1000){
        double frame=loop_now();SetLastError(0);
        if(device->lpVtbl->Present(device,NULL,NULL,NULL,NULL)!=D3D_OK||GetLastError()!=77){CloseHandle(never);return 0;}
        frames++;GetForegroundWindow();
        if(loop_now()-second>=1000){
            second=loop_now();
            if(kind=='c')WaitForSingleObject(never,60);
            if(kind=='g')loop_burn(60);
            if(kind=='l'&&loop_looked_up)loop_looked_up(never,60,FALSE);
            if(kind=='w'||kind=='s'){loop_done=0;InterlockedExchange(&loop_wanted,1);while(!loop_done)Sleep(1);}
        }
        IsWindow(NULL);
        while(loop_now()-frame<33)Sleep(2);
    }
    CloseHandle(never);return loop_presents-first==frames+1&&(!loop_copy||loop_untouched())?frames:0;
}
#endif
