/* Synthetic game module for windows/frame-profile.c. It makes the calls that a
 * return-address wrapper can get wrong, then runs the shared frame loop. */
#define COBJMACROS
#include <windows.h>
#include <math.h>
#include <setjmp.h>
#include <stdlib.h>
#include <string.h>
#include "frame-loop.h"
#define DIRECTINPUT_VERSION 0x0800
#include <dinput.h>
#include <dsound.h>

static HMODULE module;
static jmp_buf escape;
static volatile LONG other_calls;
static int WINAPI many(int a,int b,int c,int d,int e,int f,int g,int h,int i,int j){
    return a+2*b+3*c+4*d+5*e+6*f+7*g+8*h+9*i+10*j;
}
/* Exported so that GetProcAddress hands back a wrapped pointer to each. */
__declspec(dllexport) int WINAPI game_many(int a,int b,int c,int d,int e,int f,int g,int h,int i,int j){return many(a,b,c,d,e,f,g,h,i,j);}
#define EXPORT_ASM(name) ".section .drectve\n  .ascii \" -export:" name "\"\n.text\n.globl _" name "\n_" name ":\n"
__declspec(dllexport) ULONGLONG WINAPI game_wide(void){return 0x1122334455667788ull;}
/* Ends in a jump, not a call: the wrapped target returns for both. */
DWORD (WINAPI *volatile tail_target)(void);
__asm__(EXPORT_ASM("game_tail") "  jmp *_tail_target\n");
/* Calls `function` and returns nonzero if a register that must survive a call,
 * the stack pointer or the result differs afterwards. */
uint32_t registers_kept(void *function) __asm__("registers_kept");
__asm__(EXPORT_ASM("game_registers") "  movl $0x11111111,%eax\n  ret\n"
".globl registers_kept\nregisters_kept:\n"
"  pushl %ebx\n  pushl %esi\n  pushl %edi\n  pushl %ebp\n  movl 20(%esp),%ecx\n  movl %esp,%ebp\n"
"  movl $0x22222222,%ebx\n  movl $0x33333333,%esi\n  movl $0x44444444,%edi\n  call *%ecx\n"
"  subl $0x11111111,%eax\n  subl $0x22222222,%ebx\n  subl $0x33333333,%esi\n  subl $0x44444444,%edi\n"
"  orl %ebx,%eax\n  orl %esi,%eax\n  orl %edi,%eax\n  subl %esp,%ebp\n  orl %ebp,%eax\n"
"  popl %ebp\n  popl %edi\n  popl %esi\n  popl %ebx\n  ret\n");

static int compare(const void *a,const void *b){
    char text[16];wsprintfA(text,"%d",*(const int*)a);  /* a measured call inside a measured call */
    return (int)strtol(text,NULL,10)-*(const int*)b;
}
static int leave(const void *a,const void *b){(void)a;(void)b;longjmp(escape,1);}
static DWORD WINAPI other_thread(void *stop){
    while(!*(volatile LONG*)stop){SetLastError(5);GetCurrentDirectoryA(0,NULL);if(GetLastError()!=5)return 1;InterlockedIncrement(&other_calls);}
    return 0;
}
/* Returns zero, or the number of the check that failed. */
__declspec(dllexport) int WINAPI game_checks(void){
    volatile double x=atof("2.5"),y=fmod(x,1.0);if(x!=2.5||y!=.5)return 1;       /* x87 results survive */
    ULONGLONG (WINAPI *wide)(void)=(ULONGLONG(WINAPI*)(void))(void*)GetProcAddress(module,"game_wide");
    if(!wide||wide()!=0x1122334455667788ull)return 2;                                                     /* so does edx:eax */
    int numbers[64];for(int i=0;i<64;i++)numbers[i]=(i*37)%64;
    qsort(numbers,64,sizeof(int),compare);for(int i=0;i<64;i++)if(numbers[i]!=i)return 3;
    for(volatile int round=0;round<100;round++){if(!setjmp(escape))qsort(numbers,64,sizeof(int),leave);if(GetFileAttributesA("C:\\")==INVALID_FILE_ATTRIBUTES)return 4;}
    SetLastError(0);if(GetFileAttributesA("Z:\\no such folder\\NAME.dat")!=INVALID_FILE_ATTRIBUTES||GetLastError()!=ERROR_PATH_NOT_FOUND)return 5;
    typedef int (WINAPI *Many)(int,int,int,int,int,int,int,int,int,int);
    Many call=(Many)(void*)GetProcAddress(module,"game_many");if(!call||call(1,2,3,4,5,6,7,8,9,10)!=385)return 6;
    if((Many)(void*)GetProcAddress(module,"game_many")!=call)return 7;                                     /* one wrapper per function */
    tail_target=(DWORD(WINAPI*)(void))(void*)GetProcAddress(GetModuleHandleA("kernel32.dll"),"GetOEMCP");
    DWORD (*tail)(void)=(DWORD(*)(void))(void*)GetProcAddress(module,"game_tail");
    if(!tail||tail()!=GetOEMCP())return 8;
    if(registers_kept((void*)GetProcAddress(module,"game_registers")))return 9;
    volatile LONG stop=0;HANDLE thread=CreateThread(NULL,0,other_thread,(void*)&stop,0,NULL);DWORD result=1;
    for(int i=0;i<200;i++){GetCurrentDirectoryA(0,NULL);Sleep(1);}
    stop=1;WaitForSingleObject(thread,5000);GetExitCodeThread(thread,&result);CloseHandle(thread);
    return result||!other_calls?10:0;
}
/* The same path through the system's own Direct3D 8, DirectInput 8 and
 * DirectSound, where they can be opened. Returns 1, 2 and 4 for each that
 * worked, or 0x100 and up for a call that failed on an open device. */
#define TRY(call) do{if(FAILED(call))return 0x100u+__LINE__;}while(0)
static unsigned direct3d(HWND window){
    HMODULE dll=LoadLibraryA("d3d8.dll");typedef IDirect3D8 *(WINAPI *Create)(UINT);
    Create create=dll?(Create)(void*)GetProcAddress(dll,"Direct3DCreate8"):NULL;IDirect3D8 *d3d=create?create(D3D_SDK_VERSION):NULL;
    IDirect3DDevice8 *device=NULL;D3DPRESENT_PARAMETERS mode={0};
    mode.Windowed=TRUE;mode.SwapEffect=D3DSWAPEFFECT_DISCARD;mode.BackBufferFormat=D3DFMT_X8R8G8B8;mode.BackBufferWidth=320;mode.BackBufferHeight=240;
    if(!d3d||FAILED(IDirect3D8_CreateDevice(d3d,0,D3DDEVTYPE_HAL,window,D3DCREATE_SOFTWARE_VERTEXPROCESSING,&mode,&device)))return 0;
    IDirect3DTexture8 *texture=NULL;IDirect3DVertexBuffer8 *vertices=NULL;IDirect3DIndexBuffer8 *indices=NULL;IDirect3DSurface8 *surface=NULL,*target[2]={NULL,NULL};
    TRY(IDirect3DDevice8_CreateTexture(device,64,64,1,0,D3DFMT_A8R8G8B8,D3DPOOL_MANAGED,&texture));
    TRY(IDirect3DDevice8_CreateVertexBuffer(device,1024,0,D3DFVF_XYZRHW|D3DFVF_DIFFUSE,D3DPOOL_MANAGED,&vertices));
    TRY(IDirect3DDevice8_CreateIndexBuffer(device,1024,0,D3DFMT_INDEX16,D3DPOOL_MANAGED,&indices));
    TRY(IDirect3DDevice8_CreateImageSurface(device,64,64,D3DFMT_A8R8G8B8,&surface));
    /* As the client does before it draws a character: a small picture, its copy, and a look at that. */
    for(unsigned n=0;n<2;n++)TRY(IDirect3DDevice8_CreateRenderTarget(device,16,16,D3DFMT_A8R8G8B8,D3DMULTISAMPLE_NONE,TRUE,&target[n]));
    for(unsigned n=0;n<6;n++){
        static const struct {float x,y,z,w;DWORD color;} triangle[3]={{20,20,0,1,0xffff0000},{300,20,0,1,0xff00ff00},{160,220,0,1,0xff0000ff}};
        D3DLOCKED_RECT rect;BYTE *bytes;WORD order[3]={0,1,2};
        TRY(IDirect3DTexture8_LockRect(texture,0,&rect,NULL,0));memset(rect.pBits,(int)n,64*4);TRY(IDirect3DTexture8_UnlockRect(texture,0));
        TRY(IDirect3DSurface8_LockRect(surface,&rect,NULL,0));memset(rect.pBits,(int)n,64*4);TRY(IDirect3DSurface8_UnlockRect(surface));
        TRY(IDirect3DDevice8_CopyRects(device,target[0],NULL,0,target[1],NULL));
        TRY(IDirect3DSurface8_LockRect(target[1],&rect,NULL,D3DLOCK_READONLY));TRY(IDirect3DSurface8_UnlockRect(target[1]));
        TRY(IDirect3DVertexBuffer8_Lock(vertices,0,sizeof(triangle),&bytes,0));memcpy(bytes,triangle,sizeof(triangle));TRY(IDirect3DVertexBuffer8_Unlock(vertices));
        TRY(IDirect3DIndexBuffer8_Lock(indices,0,sizeof(order),&bytes,0));memcpy(bytes,order,sizeof(order));TRY(IDirect3DIndexBuffer8_Unlock(indices));
        TRY(IDirect3DDevice8_Clear(device,0,NULL,D3DCLEAR_TARGET,0xff202020,1,0));TRY(IDirect3DDevice8_BeginScene(device));
        TRY(IDirect3DDevice8_SetVertexShader(device,D3DFVF_XYZRHW|D3DFVF_DIFFUSE));
        TRY(IDirect3DDevice8_DrawPrimitiveUP(device,D3DPT_TRIANGLELIST,1,triangle,sizeof(triangle[0])));
        TRY(IDirect3DDevice8_SetStreamSource(device,0,vertices,sizeof(triangle[0])));TRY(IDirect3DDevice8_SetIndices(device,indices,0));
        TRY(IDirect3DDevice8_DrawIndexedPrimitive(device,D3DPT_TRIANGLELIST,0,3,0,1));
        TRY(IDirect3DDevice8_EndScene(device));TRY(IDirect3DDevice8_Present(device,NULL,NULL,NULL,NULL));Sleep(5);
    }
    IDirect3DSurface8_Release(surface);IDirect3DTexture8_Release(texture);for(unsigned n=0;n<2;n++)IDirect3DSurface8_Release(target[n]);
    IDirect3DDevice8_SetStreamSource(device,0,NULL,0);IDirect3DDevice8_SetIndices(device,NULL,0);
    IDirect3DVertexBuffer8_Release(vertices);IDirect3DIndexBuffer8_Release(indices);
    if(IDirect3DDevice8_Release(device)||IDirect3D8_Release(d3d))return 0x100u+__LINE__;
    return 1;
}
static unsigned input(HWND window){
    HMODULE dll=LoadLibraryA("dinput8.dll");typedef HRESULT (WINAPI *Create)(HINSTANCE,DWORD,REFIID,void**,IUnknown*);
    Create create=dll?(Create)(void*)GetProcAddress(dll,"DirectInput8Create"):NULL;IDirectInput8A *root=NULL;IDirectInputDevice8A *keyboard=NULL;
    if(!create||FAILED(create(GetModuleHandleA(NULL),DIRECTINPUT_VERSION,&IID_IDirectInput8A,(void**)&root,NULL)))return 0;
    BYTE keys[256];TRY(IDirectInput8_CreateDevice(root,&GUID_SysKeyboard,&keyboard,NULL));
    TRY(IDirectInputDevice8_SetDataFormat(keyboard,&c_dfDIKeyboard));
    TRY(IDirectInputDevice8_SetCooperativeLevel(keyboard,window,DISCL_BACKGROUND|DISCL_NONEXCLUSIVE));
    TRY(IDirectInputDevice8_Acquire(keyboard));for(unsigned n=0;n<8;n++)TRY(IDirectInputDevice8_GetDeviceState(keyboard,sizeof(keys),keys));
    IDirectInputDevice8_Unacquire(keyboard);IDirectInputDevice8_Release(keyboard);IDirectInput8_Release(root);return 2;
}
static unsigned sound(HWND window){
    HMODULE dll=LoadLibraryA("dsound.dll");typedef HRESULT (WINAPI *Create)(const GUID*,IDirectSound8**,IUnknown*);
    Create create=dll?(Create)(void*)GetProcAddress(dll,"DirectSoundCreate8"):NULL;IDirectSound8 *root=NULL;IDirectSoundBuffer *buffer=NULL;
    if(!create||FAILED(create(NULL,&root,NULL)))return 0; /* No sound device. */
    WAVEFORMATEX format={WAVE_FORMAT_PCM,1,22050,44100,2,16,0};DSBUFFERDESC wanted={0};
    wanted.dwSize=sizeof(wanted);wanted.dwFlags=DSBCAPS_CTRLVOLUME;wanted.dwBufferBytes=4096;wanted.lpwfxFormat=&format;
    TRY(IDirectSound8_SetCooperativeLevel(root,window,DSSCL_PRIORITY));TRY(IDirectSound8_CreateSoundBuffer(root,&wanted,&buffer,NULL));
    void *a=NULL,*b=NULL;DWORD na=0,nb=0,status=0;TRY(IDirectSoundBuffer_Lock(buffer,0,4096,&a,&na,&b,&nb,0));memset(a,0,na);
    TRY(IDirectSoundBuffer_Unlock(buffer,a,na,b,nb));TRY(IDirectSoundBuffer_GetStatus(buffer,&status));
    if(IDirectSoundBuffer_Release(buffer)||IDirectSound8_Release(root))return 0x100u+__LINE__;
    return 4;
}
__declspec(dllexport) unsigned WINAPI game_devices(void){
    HWND window=CreateWindowA("STATIC","LSB profile check",WS_OVERLAPPEDWINDOW|WS_VISIBLE,0,0,360,300,NULL,NULL,module,NULL);
    unsigned a=direct3d(window),b=a>=0x100?0:input(window),c=a>=0x100||b>=0x100?0:sound(window);
    DestroyWindow(window);return a>=0x100?a:b>=0x100?b:c>=0x100?c:a|b|c;
}
__declspec(dllexport) unsigned WINAPI game_loop(int kind,int seconds){return frame_loop(module,kind,seconds);}
BOOL WINAPI DllMain(HINSTANCE instance,DWORD reason,LPVOID reserved){(void)reserved;if(reason==DLL_PROCESS_ATTACH){module=instance;loop_loaded();}return TRUE;}
