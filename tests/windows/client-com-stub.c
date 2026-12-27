#define COBJMACROS
#include <windows.h>
#include <objbase.h>
#include <stdio.h>
#include "frame-loop.h"
#include "frame-pacer.h"
#define DIRECTINPUT_VERSION 0x0800
#include <dinput.h>

/* Synthetic client-interface fixture for isolated Wine CI prefixes only. */
static HMODULE module;
static CLSID probe;
static IID client_interface;
static WCHAR class_string[64];
static void identity(void){
 WCHAR path[2048];GetModuleFileNameW(module,path,2048);
 const WCHAR *name=wcsrchr(path,L'\\');name=name?name+1:path;
 const WCHAR *cls=L"{989D790D-6236-11D4-80E9-00105A81E890}",*iid=L"{989D790C-6236-11D4-80E9-00105A81E890}";
 if(!_wcsicmp(name,L"polcore.dll")){cls=L"{3501F5DD-7894-42DF-866A-A2B6527D8049}";iid=L"{E0516654-EF77-435D-AA7D-50D2C069CE34}";}
 if(!_wcsicmp(name,L"polcoreeu.dll")){cls=L"{E5966FB3-C97B-42EB-84BF-37F95EE54A9F}";iid=L"{DFEC2E93-4971-4A54-B8ED-63815C208C5A}";}
 if(!_wcsicmp(name,L"polcore.dll")&&GetFileAttributesW(L"D:\\region-jp")!=INVALID_FILE_ATTRIBUTES){cls=L"{07974581-0DF6-4EF0-BD05-604B3ADA9BE9}";iid=L"{9A30D565-A74C-4B56-B971-DCF02185B10D}";}
 if(!_wcsicmp(name,L"FFXiMain.dll")){cls=L"{1027DC46-750D-4B1F-8834-1D25B8BEBAB8}";iid=L"{493BF7B9-0C3A-43B5-BFA6-28FBEE251E3D}";}
 if(!_wcsicmp(name,L"app.dll"))cls=L"{40555AAE-53AD-4ABC-AE65-8441755E7D69}";
 if(!_wcsicmp(name,L"PolContents.dll"))cls=L"{62021866-976B-49A3-A18B-7A44869008A2}";
 if(!_wcsicmp(name,L"polcontentsINT.dll"))cls=L"{3FC1EF9A-F346-413C-BB47-ED6F9A4BD52F}";
 CLSIDFromString(cls,&probe);IIDFromString(iid,&client_interface);wcscpy(class_string,cls);
}

static HRESULT STDMETHODCALLTYPE qi(IUnknown *self, REFIID iid, void **out) {
    *out=NULL; identity(); if(!IsEqualIID(iid,&IID_IUnknown)&&!IsEqualIID(iid,&client_interface))return E_NOINTERFACE;*out=self;return S_OK;
}
static ULONG STDMETHODCALLTYPE add(IUnknown *self){(void)self;return 2;}
static ULONG WINAPI private_slot(void){return 0x1234;}
static ULONG STDMETHODCALLTYPE release(IUnknown *self){
    /* An implementation can have extra private virtual slots beyond its COM
     * interface. Startup observation must preserve them and the table itself. */
    typedef ULONG (WINAPI *Private)(void);
    if(((Private)(*(void***)self)[7])()!=0x1234)TerminateProcess(GetCurrentProcess(),98);
    return 1;
}
/* What the client asks for again and again. PlayOnline's library is polled once per
 * frame: ten uses of its locks, which have names, and once a second the table of
 * network interfaces, through functions that it had looked up by name. */
__declspec(dllexport) void WINAPI core_poll(void){
    static HANDLE guard[3];static DWORD (WINAPI *interfaces)(void*,ULONG*,BOOL);static double looked;static BYTE table[65536];
    if(!guard[0]){
        for(char n=0;n<3;n++){char name[]="LsbCoreLock0";name[11]+=n;guard[(int)n]=CreateMutexA(NULL,FALSE,name);}
        HMODULE ip=LoadLibraryA("iphlpapi.dll");interfaces=ip?(void*)GetProcAddress(ip,"GetIfTable"):NULL;
    }
    for(unsigned n=0;n<10;n++){WaitForSingleObject(guard[n%3],INFINITE);ReleaseMutex(guard[n%3]);}
    ULONG size=0;if(interfaces&&now_ms()-looked>=1000){looked=now_ms();interfaces(NULL,&size,FALSE);if(size<=sizeof(table))interfaces(table,&size,FALSE);}
}
/* The main module looks at the keyboard twice, and asks for the height of a caption. */
static void look(HWND window){
    static IDirectInputDevice8A *keyboard;static BOOL opened;IDirectInput8A *input=NULL;BYTE keys[256];DIDEVICEOBJECTDATA data[8];DWORD items=8;
    if(!opened){
        opened=TRUE;DIPROPDWORD room={{sizeof(room),sizeof(room.diph),0,DIPH_DEVICE},32};
        if(FAILED(DirectInput8Create(GetModuleHandleA(NULL),DIRECTINPUT_VERSION,&IID_IDirectInput8A,(void**)&input,NULL))||
            FAILED(IDirectInput8_CreateDevice(input,&GUID_SysKeyboard,&keyboard,NULL)))keyboard=NULL;
        else{
            IDirectInputDevice8_SetDataFormat(keyboard,&c_dfDIKeyboard);IDirectInputDevice8_SetCooperativeLevel(keyboard,window,DISCL_BACKGROUND|DISCL_NONEXCLUSIVE);
            IDirectInputDevice8_SetProperty(keyboard,DIPROP_BUFFERSIZE,&room.diph);IDirectInputDevice8_Acquire(keyboard);
        }
    }
    if(keyboard){IDirectInputDevice8_GetDeviceState(keyboard,sizeof(keys),keys);IDirectInputDevice8_GetDeviceData(keyboard,sizeof(*data),data,&items,0);}
    GetSystemMetrics(SM_CYCAPTION);
}
/* Frames with the client's own pacer: a second in the lobby, then ten in the
 * world, with one slow Windows call about once a second. The world's speed and
 * the frame rate are measured here, by the program that is being paced. It opens
 * a window like the game's: until the launcher has seen one, it looks into this
 * process four times a second and stops its threads for a moment. */
static LRESULT CALLBACK window_messages(HWND w,UINT m,WPARAM a,LPARAM b){return DefWindowProcW(w,m,a,b);}
static int *volatile nowhere=(int*)8;
static HRESULT paced_frames(BOOL crash){
    WNDCLASSW kind={.lpfnWndProc=window_messages,.hInstance=module,.lpszClassName=L"FFXiClass"};RegisterClassW(&kind);
    HWND window=CreateWindowW(L"FFXiClass",L"Synthetic game",WS_POPUP|WS_VISIBLE,0,0,640,480,NULL,NULL,module,NULL);if(!window)return E_UNEXPECTED;
    IDirect3D8 *(WINAPI *create)(UINT)=(void*)GetProcAddress(module,"Direct3DCreate8");IDirect3D8 *d3d=create?create(D3D_SDK_VERSION):NULL;
    IDirect3DDevice8 *device=NULL;D3DPRESENT_PARAMETERS mode={0};HANDLE never=CreateEventA(NULL,TRUE,FALSE,NULL);
    if(!d3d||!never||FAILED(d3d->lpVtbl->CreateDevice(d3d,0,D3DDEVTYPE_HAL,NULL,0,&mode,&device)))return E_UNEXPECTED;
    HMODULE core=GetModuleHandleW(L"polcore.dll");void (WINAPI *poll)(void)=core?(void*)GetProcAddress(core,"core_poll"):NULL;if(!poll)return E_UNEXPECTED;
    double fps[2],world[2],start=now_ms();
    for(unsigned part=0;part<2;part++){
        character=part;double moved=0,begun=0,second=now_ms(),last=0,length=part?11000:2000;unsigned frames=0,seen=0;
        for(double entered=now_ms();now_ms()-entered<length;){
            MSG message;while(PeekMessageA(&message,NULL,0,0,PM_REMOVE))DispatchMessageA(&message);
            poll();look(window);burn(4);
            if(part&&now_ms()-second>=1000){second=now_ms();WaitForSingleObject(never,60);}
            device->lpVtbl->Present(device,NULL,NULL,NULL,NULL);
            pace(object_pointer);last=now_ms();
            if(++seen==20)begun=last;else if(seen>20){frames++;moved+=step_of(object_pointer);}
            if(crash&&part&&seen==60)*nowhere=1; /* a game that stops by itself */
        }
        fps[part]=frames*1000/(last-begun);world[part]=moved*1000/60/(last-begun);
    }
    CloseHandle(never);DestroyWindow(window);
    FILE *f=_wfopen(L"Z:\\session\\rate-fixture.json",L"wb");if(!f)return E_ACCESSDENIED;
    fprintf(f,"{\"lobby\":{\"fps\":%.2f,\"world\":%.4f},\"play\":{\"fps\":%.2f,\"world\":%.4f},\"divisor\":%lu,\"seconds\":%.0f}\n",
        fps[0],world[0],fps[1],world[1],(unsigned long)paced.divisor,(now_ms()-start)/1000);fclose(f);
    return S_OK;
}
static HRESULT WINAPI game_start(void *self,IUnknown *pol,void *message){
    (void)message;
    if(pol!=(IUnknown*)self)return E_INVALIDARG; /* Observer must forward identity/arguments. */
    FILE *f=_wfopen(L"D:\\startup-result",L"rb");int kind=f?fgetc(f):'s';if(f)fclose(f);
    if(kind=='x')RaiseException(EXCEPTION_INT_DIVIDE_BY_ZERO,EXCEPTION_NONCONTINUABLE,0,NULL);
    if(kind=='h')for(;;)Sleep(100);
    if(kind=='m'||kind=='d'||kind=='p'||kind=='r'||kind=='k'){
        CLSID cls;IID iid;IUnknown *inner=NULL;
        CLSIDFromString(L"{1027DC46-750D-4B1F-8834-1D25B8BEBAB8}",&cls);
        IIDFromString(L"{493BF7B9-0C3A-43B5-BFA6-28FBEE251E3D}",&iid);
        if(IsEqualCLSID(&probe,&cls)){
            if(kind=='m')return E_OUTOFMEMORY;
            /* Main class only, as in the client: eight seconds of frames, with
             * one slow Windows call about once a second. */
            if(kind=='p'){unsigned shown=frame_loop(module,'c',8);SetLastError(1234);return shown?S_OK:E_UNEXPECTED;}
            if(kind=='r'||kind=='k'){HRESULT shown=paced_frames(kind=='k');SetLastError(1234);return shown;}
            char cwd[MAX_PATH];if(!GetCurrentDirectoryA(MAX_PATH,cwd))return E_UNEXPECTED;
            if(!SetCurrentDirectoryA("D:\\FINAL FANTASY XI"))return E_UNEXPECTED;
            HANDLE h=CreateFileA("patch.ver",GENERIC_READ,FILE_SHARE_READ,NULL,OPEN_EXISTING,0,NULL);
            if(h==INVALID_HANDLE_VALUE)return E_UNEXPECTED;
            DWORD high=0;if(GetFileSize(h,&high)!=5||high)return E_UNEXPECTED;
            char bytes[8];DWORD count=0;
            SetLastError(4321);
            if(!ReadFile(h,bytes,5,&count,NULL)||count!=5||memcmp(bytes,"hello",5))return E_UNEXPECTED;
            if(!CloseHandle(h))return E_UNEXPECTED;
            h=CreateFileA("FTABLE.DAT",GENERIC_READ,FILE_SHARE_READ,NULL,OPEN_EXISTING,0,NULL);
            if(h!=INVALID_HANDLE_VALUE||GetLastError()!=ERROR_FILE_NOT_FOUND)return E_UNEXPECTED;
            OSVERSIONINFOA info={0};info.dwOSVersionInfoSize=sizeof(info);
            if(!GetVersionExA(&info))return E_UNEXPECTED;
            HMODULE dp=LoadLibraryA("dpnhpast.dll");if(!dp)return E_UNEXPECTED;FreeLibrary(dp);
            if(!SetCurrentDirectoryA(cwd))return E_UNEXPECTED;
            SetLastError(1234);return (HRESULT)0x88770000;
        }
        /* The loader has PlayOnline's library open long before the game starts. */
        if((kind=='r'||kind=='k')&&!LoadLibraryW(L"D:\\PlayOnlineViewer\\viewer\\com\\polcore.dll"))return E_UNEXPECTED;
        HRESULT hr=CoCreateInstance(&cls,NULL,CLSCTX_INPROC_SERVER,&iid,(void**)&inner);
        if(FAILED(hr))return hr;
        typedef HRESULT (WINAPI *Start)(void*,IUnknown*,void*);
        hr=((Start)(*(void***)inner)[3])(inner,inner,NULL);IUnknown_Release(inner);
        if(kind=='d'){if(hr!=(HRESULT)0x88770000)return E_UNEXPECTED;SetLastError(1234);return S_OK;}
        return hr;
    }
    SetLastError(1234);return kind=='f'?E_FAIL:kind=='n'?S_FALSE:S_OK;
}
static void *object_vtable[]={qi,add,release,game_start,NULL,NULL,NULL,private_slot};
static IUnknown object={(IUnknownVtbl*)object_vtable};
static HRESULT STDMETHODCALLTYPE factory_qi(IClassFactory *self,REFIID iid,void **out){
    *out=NULL;if(!IsEqualIID(iid,&IID_IUnknown)&&!IsEqualIID(iid,&IID_IClassFactory))return E_NOINTERFACE;*out=self;return S_OK;
}
static ULONG STDMETHODCALLTYPE factory_add(IClassFactory *self){(void)self;return 2;}
static ULONG STDMETHODCALLTYPE factory_release(IClassFactory *self){(void)self;return 1;}
static HRESULT STDMETHODCALLTYPE create(IClassFactory *self,IUnknown *outer,REFIID iid,void **out){
    (void)self;if(outer)return CLASS_E_NOAGGREGATION;return qi(&object,iid,out);
}
static HRESULT STDMETHODCALLTYPE lock(IClassFactory *self,BOOL value){(void)self;(void)value;return S_OK;}
static IClassFactoryVtbl factory_vtable={factory_qi,factory_add,factory_release,create,lock};
static IClassFactory factory={&factory_vtable};
BOOL WINAPI DllMain(HINSTANCE instance,DWORD reason,LPVOID reserved){(void)reserved;if(reason==DLL_PROCESS_ATTACH)module=instance;return TRUE;}
__declspec(dllexport) HRESULT WINAPI DllRegisterServer(void){
    identity();
    if(GetFileAttributesW(L"D:\\fail-registration")!=INVALID_FILE_ATTRIBUTES)return E_ACCESSDENIED;
    HKEY key;WCHAR path[32768];DWORD n=GetModuleFileNameW(module,path,32768);
    if(!n||n>=32768)return E_FAIL;
    WCHAR key_path[256];swprintf(key_path,256,L"Software\\Classes\\CLSID\\%ls\\InprocServer32",class_string);
    LONG e=RegCreateKeyExW(HKEY_LOCAL_MACHINE,key_path,0,NULL,0,KEY_SET_VALUE|KEY_WOW64_32KEY,NULL,&key,NULL);
    if(e)return HRESULT_FROM_WIN32(e);
    e=RegSetValueExW(key,NULL,0,REG_SZ,(BYTE*)path,(n+1)*sizeof(WCHAR));RegCloseKey(key);return HRESULT_FROM_WIN32(e);
}
__declspec(dllexport) HRESULT WINAPI DllGetClassObject(REFCLSID clsid,REFIID iid,void **out){
    identity();if(GetFileAttributesW(L"D:\\fail-com")!=INVALID_FILE_ATTRIBUTES)return E_NOINTERFACE;
    if(!IsEqualCLSID(clsid,&probe))return CLASS_E_CLASSNOTAVAILABLE;return factory_qi(&factory,iid,out);
}
__declspec(dllexport) HRESULT WINAPI DllCanUnloadNow(void){return S_FALSE;}
