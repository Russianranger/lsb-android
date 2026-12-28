/* Runs windows/visibility.h against a model of the client's check, with the client's own
 * way of reading. The model comes from public descriptions: docs/busy-places-0.11.0.md.
 *
 *   visibility-check.exe <shared file> <case>     with the stand-in of visibility-d3d.c
 *   visibility-screen.exe <shared file> <case>    with the system's Direct3D 8 */
#define COBJMACROS
#include "frame-pacer.h"
#include <d3d8.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

/* The client's object for one character: the picture that is drawn, and the copy that it
 * reads. All of them share both. */
typedef struct {IDirect3DSurface8 *drawn,*copy;} Check;
static IDirect3DDevice8 *device __asm__("model_device") __attribute__((used));
static struct {void *unknown[2];IDirect3DSurface8 *copy;} manager;
static void *decoy __asm__("model_decoy") __attribute__((used))=&manager; /* knows the copy as well, but is not a character */
static const RECT whole __asm__("model_whole") __attribute__((used))={0,0,16,16};
/* Every second pixel of every second row, by one bit: 0 is hidden, 256 fully visible. */
static __attribute__((used,cdecl,noinline)) uint32_t count(const D3DLOCKED_RECT *area) __asm__("model_count");
static uint32_t count(const D3DLOCKED_RECT *area){
    uint32_t n=0;for(unsigned y=0;y<16;y+=2)for(unsigned x=0;x<16;x+=2)n+=((const uint8_t*)area->pBits)[y*(unsigned)area->Pitch+x*4]>>7&1;
    return n*4;
}
/* Copy, read and count, with the object in one of the registers that a function must keep.
 * The others hold what is easily mistaken for it. The client's own function passes the same
 * things: one part that is the whole picture, for the copy and for the reading. */
#define READER(name,object) \
    ".p2align 4\n" name ":\n\tpushl %ebx\n\tpushl %ebp\n\tpushl %esi\n\tpushl %edi\n\tsubl $16,%esp\n" \
    "\tmovl model_decoy,%ebx\n\tmovl model_decoy,%esi\n\tmovl $12345,%edi\n\tmovl %esp,%ebp\n\tmovl %ecx," object "\n" \
    "\tpushl $0\n\tpushl 4(" object ")\n\tpushl $1\n\tpushl $model_whole\n\tpushl (" object ")\n\tmovl model_device,%eax\n\tpushl %eax\n\tmovl (%eax),%eax\n\tcall *112(%eax)\n" \
    "\tmovl %esp,%eax\n\tpushl $16\n\tpushl $model_whole\n\tpushl %eax\n\tmovl 4(" object "),%eax\n\tpushl %eax\n\tmovl (%eax),%eax\n\tcall *36(%eax)\n" \
    "\ttestl %eax,%eax\n\tjs 1f\n\tmovl %esp,%eax\n\tpushl %eax\n\tcall model_count\n\taddl $4,%esp\n\tmovl %eax,8(%esp)\n" \
    "\tmovl 4(" object "),%eax\n\tpushl %eax\n\tmovl (%eax),%eax\n\tcall *40(%eax)\n\tmovl 8(%esp),%eax\n\tjmp 2f\n1:\tmovl $-1,%eax\n" \
    "2:\taddl $16,%esp\n\tpopl %edi\n\tpopl %esi\n\tpopl %ebp\n\tpopl %ebx\n\tret\n"
__asm__(".text\n" READER("model_ebp","%ebp") READER("model_esi","%esi") READER("model_ebx","%ebx") READER("model_edi","%edi"));
typedef uint32_t (__attribute__((thiscall)) *Reader)(Check*);
extern uint32_t __attribute__((thiscall)) in_ebp(Check*) __asm__("model_ebp");
extern uint32_t __attribute__((thiscall)) in_esi(Check*) __asm__("model_esi");
extern uint32_t __attribute__((thiscall)) in_ebx(Check*) __asm__("model_ebx");
extern uint32_t __attribute__((thiscall)) in_edi(Check*) __asm__("model_edi");
#ifndef REAL_DEVICE
static const Reader readers[]={in_ebp,in_esi,in_ebx,in_edi};
#endif

static volatile uint32_t *shared;
enum {MODE=4,HEAT,STATE=10,UNAVAILABLE,PART=27,SIGHT=45240/4,OPTIONS=45544/4};
enum {WAY_CHECKS=SIGHT+1,WAY_ANSWERED,WAY_FIRST,WAY_HELD,WAY_EXACT,WAY_EXACT_US,WAY_NOBODY,WAY_TWICE,WAY_CHARACTERS,WAY_ANSWER_US,WAY_SLOWEST,WAY_SLOW,WAY_LOST};
static void (WINAPI *publish)(void);
static void attach(const char *path,uint32_t options){
    SetEnvironmentVariableA("LSB_FRAME_RATE",path);
    HANDLE file=CreateFileA(path,GENERIC_READ|GENERIC_WRITE,FILE_SHARE_READ|FILE_SHARE_WRITE,NULL,OPEN_EXISTING,0,NULL);
    HANDLE map=file==INVALID_HANDLE_VALUE?NULL:CreateFileMappingA(file,NULL,PAGE_READWRITE,0,0,NULL);
    shared=map?MapViewOfFile(map,FILE_MAP_ALL_ACCESS,0,0,0):NULL;
    HMODULE control=LoadLibraryA("frame-rate.dll");
    void (WINAPI *start)(HMODULE)=control?(void*)GetProcAddress(control,"LsbFrameRateModules"):NULL;
    publish=control?(void*)GetProcAddress(control,"LsbFrameRatePublish"):NULL;
    if(!shared||!start||!publish){printf("LSB_SIGHT control not loaded\n");ExitProcess(4);}
    shared[MODE]=1;shared[OPTIONS]=options;start(GetModuleHandleA(NULL));
}
#define CHECK(x) do{HRESULT h_=(x);if(FAILED(h_)){printf("LSB_SIGHT failed %s %08lx\n",#x,(unsigned long)h_);fflush(stdout);ExitProcess(3);}}while(0)
static IDirect3D8 *direct3d;static IDirect3DSurface8 *drawn,*copy;static HWND window;
#ifdef REAL_DEVICE
static IDirect3DTexture8 *drawn_texture;static IDirect3DSurface8 *back,*depth;
typedef struct {float x,y,z,w;DWORD color;} Corner;
static void quad(float x,float y,float w,float h,DWORD color){
    Corner v[4]={{x-.5f,y-.5f,.5f,1,color},{x+w-.5f,y-.5f,.5f,1,color},{x-.5f,y+h-.5f,.5f,1,color},{x+w-.5f,y+h-.5f,.5f,1,color}};
    CHECK(IDirect3DDevice8_DrawPrimitiveUP(device,D3DPT_TRIANGLESTRIP,2,v,sizeof(*v)));
}
static void draw(unsigned halves){
    CHECK(IDirect3DDevice8_SetRenderTarget(device,drawn,NULL));quad(0,0,16,16,0xff000000);if(halves)quad(0,0,halves*8.0f,16,0xffffffff);
    CHECK(IDirect3DDevice8_SetRenderTarget(device,back,depth));
}
#else
__declspec(dllimport) extern volatile LONG fake_waits,fake_alive,fake_locks,fake_misuse;
__declspec(dllimport) void WINAPI fake_draw(IDirect3DSurface8*,unsigned);
static void draw(unsigned halves){fake_draw(drawn,halves);}
#endif
static void open_device(void){
    if(!direct3d)direct3d=Direct3DCreate8(D3D_SDK_VERSION);
    if(!direct3d){printf("LSB_SIGHT no Direct3D 8\n");ExitProcess(6);}
    D3DPRESENT_PARAMETERS p={.BackBufferWidth=640,.BackBufferHeight=360,.BackBufferFormat=D3DFMT_X8R8G8B8,.BackBufferCount=1,.SwapEffect=D3DSWAPEFFECT_DISCARD,
        .hDeviceWindow=window,.Windowed=TRUE,.EnableAutoDepthStencil=TRUE,.AutoDepthStencilFormat=D3DFMT_D24S8};
    CHECK(IDirect3D8_CreateDevice(direct3d,0,D3DDEVTYPE_HAL,window,D3DCREATE_HARDWARE_VERTEXPROCESSING,&p,&device));
#ifdef REAL_DEVICE
    CHECK(IDirect3DDevice8_CreateTexture(device,16,16,1,D3DUSAGE_RENDERTARGET,D3DFMT_A8R8G8B8,D3DPOOL_DEFAULT,&drawn_texture));
    CHECK(IDirect3DTexture8_GetSurfaceLevel(drawn_texture,0,&drawn));
    CHECK(IDirect3DDevice8_GetRenderTarget(device,&back));CHECK(IDirect3DDevice8_GetDepthStencilSurface(device,&depth));
    CHECK(IDirect3DDevice8_SetVertexShader(device,D3DFVF_XYZRHW|D3DFVF_DIFFUSE));
    static const DWORD states[][2]={{D3DRS_LIGHTING,0},{D3DRS_ZENABLE,0},{D3DRS_CULLMODE,D3DCULL_NONE},{D3DRS_ALPHABLENDENABLE,1},{D3DRS_SRCBLEND,D3DBLEND_SRCALPHA},{D3DRS_DESTBLEND,D3DBLEND_INVSRCALPHA}};
    for(unsigned n=0;n<sizeof(states)/sizeof(*states);n++)IDirect3DDevice8_SetRenderState(device,states[n][0],states[n][1]);
#else
    CHECK(IDirect3DDevice8_CreateRenderTarget(device,16,16,D3DFMT_A8R8G8B8,D3DMULTISAMPLE_NONE,FALSE,&drawn));
#endif
    CHECK(IDirect3DDevice8_CreateRenderTarget(device,16,16,D3DFMT_A8R8G8B8,D3DMULTISAMPLE_NONE,TRUE,&copy));manager.copy=copy;
}
static ULONG close_device(void){
#ifdef REAL_DEVICE
    IDirect3DSurface8_Release(back);IDirect3DSurface8_Release(depth);IDirect3DTexture8_Release(drawn_texture);
#endif
    IDirect3DSurface8_Release(drawn);IDirect3DSurface8_Release(copy);ULONG left=IDirect3DDevice8_Release(device);device=NULL;return left;
}
static unsigned frames;
static void next(void){
    CHECK(IDirect3DDevice8_Present(device,NULL,NULL,NULL,NULL));
    MSG m;while(window&&PeekMessageA(&m,NULL,0,0,PM_REMOVE))DispatchMessageA(&m);
    pace(object_pointer);frames++;
}

/* What each character should be told, by the words in windows/visibility.h: the picture of
 * its newest check that is at least three frames old, and the one before that if the
 * character would go out of sight for the first time. */
#define CHARACTERS 48u
#define KEPT 256u
typedef struct {Check check;unsigned frame[KEPT],halves[KEPT],count;BOOL shown;} Known;
static Known known[CHARACTERS];
static unsigned wrong,checked,told_visible,told_again;
static uint32_t expected(Known *k){
    unsigned n=k->count;while(n&&frames-k->frame[(n-1)%KEPT]<3)n--;
    if(!n||frames-k->frame[(n-1)%KEPT]>600){k->shown=FALSE;told_visible++;return 256;}
    unsigned halves=k->halves[(n-1)%KEPT];
    if(!halves&&k->shown&&n>1){k->shown=FALSE;told_again++;return k->halves[(n-2)%KEPT]*128;}
    k->shown=halves!=0;return halves*128;
}
static void one_check(Known *k,unsigned halves,Reader reader,BOOL exact){
    uint32_t want=exact?halves*128:expected(k);draw(halves);uint32_t got=reader(&k->check);checked++;
    if(got!=want&&wrong++<8)printf("LSB_SIGHT frame %u character %u told %lu, not %lu\n",frames,(unsigned)(k-known),(unsigned long)got,(unsigned long)want);
    k->frame[k->count%KEPT]=frames;k->halves[k->count%KEPT]=halves;k->count++;
}
static unsigned dice(void){static uint32_t x=20261227;x^=x<<13;x^=x>>17;x^=x<<5;return x>>8;}
/* A character stays as it is for a while, and then changes. */
static unsigned now_visible(unsigned n){static unsigned halves[CHARACTERS];if(dice()%5==0)halves[n]=dice()%3;return halves[n];}
static void begin(void){
    memset(known,0,sizeof(known));for(unsigned n=0;n<CHARACTERS;n++)known[n].check=(Check){drawn,copy};
    /* The control needs a few frames before it knows the client's timing. */
    for(unsigned n=0;n<4;n++)next();
    wrong=checked=told_visible=told_again=0;
}
#ifndef REAL_DEVICE
/* The recorder on top, as in a launch with both: it wraps what the frame rate control has put there. */
static void (WINAPI *publish_frames)(void);
static void record(const char *path){
    char file[MAX_PATH+8];snprintf(file,sizeof(file),"%s.frames",path);SetEnvironmentVariableA("LSB_FRAME_PROFILE",file);
    HMODULE recorder=LoadLibraryA("frame-profile.dll");
    void (WINAPI *start)(HMODULE,HMODULE)=recorder?(void*)GetProcAddress(recorder,"LsbFrameProfileModules"):NULL;
    publish_frames=recorder?(void*)GetProcAddress(recorder,"LsbFrameProfilePublish"):NULL;
    if(!start||!publish_frames){printf("LSB_SIGHT recorder not loaded\n");ExitProcess(4);}
    start(GetModuleHandleA(NULL),NULL);
}
static LONG waits_before;
static void told(const char *what){
    publish();printf("LSB_SIGHT case=%s checked=%u wrong=%u waits=%ld visible=%u again=%u misuse=%ld\n",what,checked,wrong,fake_waits-waits_before,told_visible,told_again,fake_misuse);fflush(stdout);
    waits_before=fake_waits;
}
static DWORD WINAPI elsewhere(void *surface){
    D3DLOCKED_RECT area;HRESULT hr=IDirect3DSurface8_LockRect((IDirect3DSurface8*)surface,&area,&whole,D3DLOCK_READONLY);uint32_t n=SUCCEEDED(hr)?count(&area):999;
    if(SUCCEEDED(hr))IDirect3DSurface8_UnlockRect((IDirect3DSurface8*)surface);
    return n;
}
#endif

int wmain(int argc,WCHAR **wide){
    static char argv[3][MAX_PATH];
    if(argc!=3)return 2;
    for(int n=1;n<3;n++)if(!WideCharToMultiByte(CP_ACP,0,wide[n],-1,argv[n],MAX_PATH,NULL,NULL))return 2;
    timeBeginPeriod(1);const char *path=argv[1],*what=argv[2];
#ifndef REAL_DEVICE
    if(!strcmp(what,"answers")){
        attach(path,1);open_device();begin();waits_before=fake_waits;
        /* Every fourth frame, as the client does, with each register in turn. */
        for(unsigned r=0;r<4;r++){
            for(unsigned n=0;n<200;n++){for(unsigned c=0;c<CHARACTERS/2;c++)if((n+c)%4==0)one_check(&known[c],now_visible(c),readers[r],FALSE);next();}
            static const char *const names[]={"ebp","esi","ebx","edi"};told(names[r]);
        }
        /* In every frame, in every second one, and after a long time. */
        for(unsigned n=0;n<200;n++){for(unsigned c=0;c<4;c++)one_check(&known[c+24],now_visible(c+24),in_ebp,FALSE);next();}told("each-frame");
        for(unsigned n=0;n<200;n++){for(unsigned c=0;c<4;c++)if(n%2)one_check(&known[c+28],now_visible(c+28),in_ebp,FALSE);next();}told("each-second");
        for(unsigned c=0;c<4;c++)one_check(&known[c],2,in_ebp,FALSE);for(unsigned n=0;n<620;n++)next();
        for(unsigned c=0;c<8;c++)one_check(&known[c],0,in_ebp,FALSE);told("much-later");
        /* More characters than there is room for: some start again as visible, but no answer is another one's. */
        static Check crowd[4000];unsigned bad=0;for(unsigned n=0;n<4000;n++)crowd[n]=(Check){drawn,copy};
        for(unsigned round=0;round<3;round++)for(unsigned n=0;n<4000;n++){draw(n%2);uint32_t got=in_ebp(&crowd[n]);if(got!=256&&got!=n%2*128u)bad++;if(n%40==39)next();}
        checked=12000;wrong=bad;told_visible=told_again=0;told("crowd");
        return 0;
    }
    if(!strcmp(what,"exact")){
        attach(path,0);open_device();begin();waits_before=fake_waits;
        for(unsigned n=0;n<100;n++){for(unsigned c=0;c<8;c++)one_check(&known[c],now_visible(c),readers[c%4],TRUE);next();}told("off");
        shared[OPTIONS]=1;next(); /* and during play */
        for(unsigned n=0;n<100;n++){for(unsigned c=0;c<8;c++)if((n+c)%4==0)one_check(&known[c+8],now_visible(c),in_esi,FALSE);next();}told("on");
        shared[OPTIONS]=0;next();for(unsigned n=0;n<20;n++){one_check(&known[0],now_visible(0),in_ebp,TRUE);next();}told("off-again");
        return 0;
    }
    if(!strcmp(what,"strangers")){
        attach(path,1);open_device();begin();waits_before=fake_waits;Known *k=&known[0];D3DLOCKED_RECT area;
        /* A second check in one frame is a reading of its own. */
        for(unsigned n=0;n<40;n++){if(n%4==0){one_check(k,n/4%3,in_ebp,FALSE);one_check(&known[1],n/4%2,in_ebp,FALSE);
            unsigned before=k->count;BOOL shown=k->shown;one_check(k,(n/4+1)%3,in_ebp,TRUE);k->count=before;k->shown=shown;}next();}
        told("twice");
        /* One object for everybody: nobody's old picture may be given to somebody else. */
        unsigned bad=0;for(unsigned n=0;n<40;n++){for(unsigned c=0;c<6;c++){unsigned halves=dice()%3;draw(halves);uint32_t got=in_ebp(&known[2].check);if(n&&got!=halves*128)bad++;}next();}
        checked=240;wrong=bad;told("shared");
        /* Not a check: a caller without an object, another thread, another kind of reading, another size. */
        Check nobody={drawn,copy};checked=wrong=0;
        for(unsigned n=0;n<8;n++){
            draw(n%3);CHECK(IDirect3DDevice8_CopyRects(device,drawn,NULL,0,copy,NULL));CHECK(IDirect3DSurface8_LockRect(copy,&area,NULL,D3DLOCK_READONLY));
            checked++;if(count(&area)!=n%3*128)wrong++;IDirect3DSurface8_UnlockRect(copy);next();
        }
        for(unsigned n=0;n<12;n++){
            draw(n%3);in_ebp(&nobody);HANDLE other=CreateThread(NULL,0,elsewhere,copy,0,NULL);DWORD seen=0;
            WaitForSingleObject(other,INFINITE);GetExitCodeThread(other,&seen);CloseHandle(other);checked++;if(seen!=n%3*128)wrong++;
            /* The client's own copy is always there, for whoever reads it in another way. */
            CHECK(IDirect3DSurface8_LockRect(copy,&area,&whole,0));checked++;if(count(&area)!=n%3*128)wrong++;IDirect3DSurface8_UnlockRect(copy);
            for(unsigned skip=0;skip<4;skip++)next();
        }
        IDirect3DSurface8 *large[2];for(unsigned n=0;n<2;n++)CHECK(IDirect3DDevice8_CreateRenderTarget(device,32,32,D3DFMT_A8R8G8B8,D3DMULTISAMPLE_NONE,TRUE,&large[n]));
        for(unsigned n=0;n<8;n++){
            fake_draw(large[0],n%3);CHECK(IDirect3DDevice8_CopyRects(device,large[0],NULL,0,large[1],NULL));CHECK(IDirect3DSurface8_LockRect(large[1],&area,NULL,D3DLOCK_READONLY));
            checked++;if(count(&area)!=n%3*128)wrong++;IDirect3DSurface8_UnlockRect(large[1]);next();
        }
        for(unsigned n=0;n<2;n++)IDirect3DSurface8_Release(large[n]);
        /* A check that goes to one surface says nothing about another one that is read after it. */
        IDirect3DSurface8 *second;CHECK(IDirect3DDevice8_CreateRenderTarget(device,16,16,D3DFMT_A8R8G8B8,D3DMULTISAMPLE_NONE,TRUE,&second));
        static Check aside;aside=(Check){drawn,second};draw(1);CHECK(IDirect3DDevice8_CopyRects(device,drawn,NULL,0,copy,NULL));
        for(unsigned n=0;n<8;n++){
            draw(n%2*2);uint32_t seen=in_ebp(&aside);
            CHECK(IDirect3DSurface8_LockRect(copy,&area,&whole,D3DLOCK_READONLY));checked++;if(count(&area)!=128||(n<3&&seen!=256))wrong++;IDirect3DSurface8_UnlockRect(copy);next();
        }
        IDirect3DSurface8_Release(second);
        told("strangers");return 0;
    }
    if(!strcmp(what,"end")){
        attach(path,1);
        for(unsigned round=0;round<3;round++){ /* the last reference of the client ends the device, whatever it lets go of last */
            open_device();begin();waits_before=fake_waits;
            for(unsigned n=0;n<40;n++){for(unsigned c=0;c<16;c++)if((n+c)%4==0)one_check(&known[c],now_visible(c),in_ebp,FALSE);next();}
            LONG alive=fake_alive;ULONG left;
            if(round==1){left=IDirect3DDevice8_Release(device);IDirect3DSurface8_Release(drawn);left=IDirect3DSurface8_Release(copy);device=NULL;}else left=close_device();
            printf("LSB_SIGHT case=round-%u checked=%u wrong=%u waits=%ld alive=%ld left=%lu after=%ld misuse=%ld\n",round,checked,wrong,fake_waits-waits_before,alive,(unsigned long)left,fake_alive,fake_misuse);
        }
        return 0;
    }
    if(!strcmp(what,"compare")){
        attach(path,1|2|4);record(path);open_device();begin();waits_before=fake_waits;uint32_t part=9;double start=now_ms();
        while(now_ms()-start<62000){
            /* The same picture twice in a row, so that one more look before it goes out of sight changes nothing. */
            for(unsigned c=0;c<CHARACTERS/2;c++)if((frames+c)%4==0)one_check(&known[c],2,in_ebp,FALSE);
            burn(3);next();
            if(shared[PART]!=part){part=shared[PART];printf("LSB_SIGHT part=%lu at=%.1f waits=%ld\n",(unsigned long)part,(now_ms()-start)/1000,fake_waits-waits_before);fflush(stdout);}
        }
        told("compare");publish_frames();return 0;
    }
#else
    if(!strcmp(what,"wait")||!strcmp(what,"answer")){
        WNDCLASSA kind={.lpfnWndProc=DefWindowProcA,.hInstance=GetModuleHandleA(NULL),.lpszClassName="LsbVisibility"};RegisterClassA(&kind);
        window=CreateWindowA("LsbVisibility","Visibility",WS_POPUP|WS_VISIBLE,0,0,640,360,NULL,NULL,kind.hInstance,NULL);
        BOOL exact=!strcmp(what,"wait");attach(path,!exact);open_device();begin();CHECK(IDirect3DDevice8_BeginScene(device));
        double start=now_ms(),scene=0;unsigned total=360;
        for(unsigned n=0;n<total;n++){
            if(n==40){publish();start=now_ms();scene=0;for(unsigned i=SIGHT;i<OPTIONS-60;i++)(void)shared[i];}
            double t=now_ms();
            for(unsigned c=0;c<32;c++){
                /* A part of the scene, then a character: the chip has something to do before each picture. */
                if(c%4==0){quad((float)(c%7),(float)(n%5),600,340,0x20000000|(n*7+c*1300));burn(.4);}
                if((n+c)%4==0)one_check(&known[c],now_visible(c),in_ebp,exact);
            }
            CHECK(IDirect3DDevice8_EndScene(device));scene+=now_ms()-t;next();CHECK(IDirect3DDevice8_BeginScene(device));
        }
        CHECK(IDirect3DDevice8_EndScene(device));publish();
        printf("LSB_SIGHT case=%s checked=%u wrong=%u again=%u scene_ms=%.2f frame_ms=%.2f exact=%lu exact_us=%lu answered=%lu answer_us=%lu slowest_us=%lu slow=%lu lost=%lu\n",what,checked,wrong,told_again,
            scene/(total-40),(now_ms()-start)/(total-40),(unsigned long)shared[WAY_EXACT],(unsigned long)shared[WAY_EXACT_US],(unsigned long)shared[WAY_ANSWERED],(unsigned long)shared[WAY_ANSWER_US],
            (unsigned long)shared[WAY_SLOWEST],(unsigned long)shared[WAY_SLOW],(unsigned long)shared[WAY_LOST]);
        ULONG left=close_device();printf("LSB_SIGHT device left=%lu\n",(unsigned long)left);
        return 0;
    }
#endif
    return 2;
}
