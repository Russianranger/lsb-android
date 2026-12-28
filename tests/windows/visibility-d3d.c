/* App-owned stand-in for Direct3D 8 in the visibility tests. Copies are done by a
 * graphics chip that runs two frames behind, and a reading that comes too early is
 * counted as a wait. Everything else is as strict as the real thing: one method
 * table per kind of object, in memory that cannot be written, and objects that keep
 * their device alive. */
#define COBJMACROS
#include <windows.h>
#include <d3d8.h>
#include <stddef.h>
#include <stdint.h>
#include <string.h>

typedef struct {void *const *table;LONG references;} Device;
typedef struct {void *const *table;LONG references;Device *device;D3DSURFACE_DESC kind;uint32_t pixel[32*32],coming[32*32];unsigned due;BOOL locked;} Surface;
static Device device;static unsigned frame=100;
__declspec(dllexport) volatile LONG fake_waits,fake_alive,fake_locks,fake_misuse;

static HRESULT WINAPI unused(void){fake_misuse++;return E_NOTIMPL;}
static ULONG WINAPI device_add(Device *d){return (ULONG)InterlockedIncrement(&d->references);}
static ULONG WINAPI device_release(Device *d){LONG n=InterlockedDecrement(&d->references);if(!n)fake_alive--;if(n<0)fake_misuse++;return (ULONG)n;}
static ULONG WINAPI surface_add(Surface *s){return (ULONG)InterlockedIncrement(&s->references);}
static ULONG WINAPI surface_release(Surface *s){
    LONG n=InterlockedDecrement(&s->references);
    if(!n){IDirect3DDevice8 *d=(IDirect3DDevice8*)s->device;fake_alive--;HeapFree(GetProcessHeap(),0,s);IDirect3DDevice8_Release(d);} /* through the table, as DXVK does */
    return (ULONG)n;
}
static HRESULT WINAPI surface_kind(Surface *s,D3DSURFACE_DESC *out){*out=s->kind;return D3D_OK;}
static HRESULT WINAPI surface_lock(Surface *s,D3DLOCKED_RECT *area,const RECT *part,DWORD flags){
    if(s->locked||!area)return D3DERR_INVALIDCALL;
    fake_locks++;(void)flags;
    if(s->due){if(frame<s->due){fake_waits++;Sleep(2);}memcpy(s->pixel,s->coming,sizeof(s->pixel));s->due=0;} /* two milliseconds for the chip to catch up */
    s->locked=TRUE;area->Pitch=32*4;area->pBits=s->pixel+(part?part->top*32+part->left:0);return D3D_OK;
}
static HRESULT WINAPI surface_unlock(Surface *s){if(!s->locked)return D3DERR_INVALIDCALL;s->locked=FALSE;return D3D_OK;}
#define AT(type,member) [offsetof(type,member)/sizeof(void*)]
#pragma GCC diagnostic push
#pragma GCC diagnostic ignored "-Woverride-init"
static void *const surface_table[sizeof(IDirect3DSurface8Vtbl)/sizeof(void*)]={
    [0 ... sizeof(IDirect3DSurface8Vtbl)/sizeof(void*)-1]=unused,
    AT(IDirect3DSurface8Vtbl,AddRef)=surface_add,AT(IDirect3DSurface8Vtbl,Release)=surface_release,
    AT(IDirect3DSurface8Vtbl,GetDesc)=surface_kind,AT(IDirect3DSurface8Vtbl,LockRect)=surface_lock,AT(IDirect3DSurface8Vtbl,UnlockRect)=surface_unlock};
static HRESULT surface_new(Device *d,UINT width,UINT height,D3DFORMAT format,DWORD usage,D3DPOOL pool,IDirect3DSurface8 **out){
    if(width>32||height>32)return D3DERR_INVALIDCALL;
    Surface *s=HeapAlloc(GetProcessHeap(),HEAP_ZERO_MEMORY,sizeof(*s));if(!s)return E_OUTOFMEMORY;
    s->table=surface_table;s->references=1;s->device=d;s->kind=(D3DSURFACE_DESC){format,D3DRTYPE_SURFACE,usage,pool,width*height*4,D3DMULTISAMPLE_NONE,width,height};
    device_add(d);fake_alive++;*out=(IDirect3DSurface8*)s;return D3D_OK;
}
static HRESULT WINAPI new_target(Device *d,UINT width,UINT height,D3DFORMAT format,D3DMULTISAMPLE_TYPE type,BOOL lockable,IDirect3DSurface8 **out){
    (void)type;(void)lockable;return surface_new(d,width,height,format,D3DUSAGE_RENDERTARGET,D3DPOOL_DEFAULT,out);
}
static HRESULT WINAPI new_image(Device *d,UINT width,UINT height,D3DFORMAT format,IDirect3DSurface8 **out){return surface_new(d,width,height,format,0,D3DPOOL_SYSTEMMEM,out);}
static HRESULT WINAPI copy(Device *d,Surface *from,const RECT *parts,UINT count,Surface *to,const POINT *places){
    /* A whole picture, either as nothing or as one part that is all of it. */
    if(!d||!from||!to||from==to||from->locked||to->locked||from->kind.Width!=to->kind.Width||(!parts)!=(!count)||count>1||(places&&(places->x||places->y))||
        (parts&&(parts->left||parts->top||parts->right!=(LONG)from->kind.Width||parts->bottom!=(LONG)from->kind.Height)))return D3DERR_INVALIDCALL;
    memcpy(to->coming,from->due?from->coming:from->pixel,sizeof(to->coming));to->due=frame+3;return D3D_OK;
}
static HRESULT WINAPI present(Device *d,const RECT *a,const RECT *b,HWND w,const RGNDATA *r){(void)d;(void)a;(void)b;(void)w;(void)r;frame++;return D3D_OK;}
static void *const device_table[sizeof(IDirect3DDevice8Vtbl)/sizeof(void*)]={
    [0 ... sizeof(IDirect3DDevice8Vtbl)/sizeof(void*)-1]=unused,
    AT(IDirect3DDevice8Vtbl,AddRef)=device_add,AT(IDirect3DDevice8Vtbl,Release)=device_release,AT(IDirect3DDevice8Vtbl,Present)=present,
    AT(IDirect3DDevice8Vtbl,CreateRenderTarget)=new_target,AT(IDirect3DDevice8Vtbl,CreateImageSurface)=new_image,AT(IDirect3DDevice8Vtbl,CopyRects)=copy};
static HRESULT WINAPI new_device(void *self,UINT a,D3DDEVTYPE t,HWND w,DWORD f,D3DPRESENT_PARAMETERS *p,Device **out){
    (void)self;(void)a;(void)t;(void)w;(void)f;(void)p;if(device.references>0)return D3DERR_INVALIDCALL;
    device.table=device_table;device.references=1;fake_alive++;*out=&device;return D3D_OK;
}
static ULONG WINAPI one(void *self){(void)self;return 1;}
static void *const d3d_table[sizeof(IDirect3D8Vtbl)/sizeof(void*)]={
    [0 ... sizeof(IDirect3D8Vtbl)/sizeof(void*)-1]=unused,
    AT(IDirect3D8Vtbl,AddRef)=one,AT(IDirect3D8Vtbl,Release)=one,AT(IDirect3D8Vtbl,CreateDevice)=new_device};
#pragma GCC diagnostic pop
static struct {void *const *table;} d3d={d3d_table};
__declspec(dllexport) IDirect3D8 *WINAPI Direct3DCreate8(UINT version){return version==D3D_SDK_VERSION?(IDirect3D8*)&d3d:NULL;}
/* What the chip draws: nothing, the left half, or everything. */
__declspec(dllexport) void WINAPI fake_draw(IDirect3DSurface8 *surface,unsigned halves){
    Surface *s=(Surface*)surface;s->due=0;for(unsigned y=0;y<32;y++)for(unsigned x=0;x<32;x++)s->pixel[y*32+x]=x<halves*8?0xffffffffu:0xff000000u;
}
