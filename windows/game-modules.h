/* How the opt-in in-game DLLs reach the game. The loader creates the FFXI entry
 * class, and that module creates the main class. Import slots are pointers, so
 * nothing here changes an instruction or a file.
 *
 * The including file provides both callbacks:
 *   game_failed()                 a slot could not be changed
 *   game_ready(main,core,entry)   the client's modules are loaded and unpacked */
#ifndef LSB_GAME_MODULES_H
#define LSB_GAME_MODULES_H
#include <windows.h>
#include <objbase.h>
#include <stdint.h>
#include <string.h>

static void game_failed(void);
static void game_ready(HMODULE main,HMODULE core,HMODULE entry);

static BOOL executable(const void *address){
    MEMORY_BASIC_INFORMATION info;
    return address&&VirtualQuery(address,&info,sizeof(info))&&info.State==MEM_COMMIT&&
        (info.Protect&(PAGE_EXECUTE|PAGE_EXECUTE_READ|PAGE_EXECUTE_READWRITE|PAGE_EXECUTE_WRITECOPY));
}
static BOOL redirect(void **pointer,void *value){
    DWORD old,unused,access=executable(pointer)?PAGE_EXECUTE_READWRITE:PAGE_READWRITE;
    if(!VirtualProtect(pointer,sizeof(*pointer),access,&old)){game_failed();return FALSE;}
    InterlockedExchangePointer(pointer,value);
    if(!VirtualProtect(pointer,sizeof(*pointer),old,&unused))game_failed();
    return TRUE;
}
static IMAGE_NT_HEADERS32 *headers(HMODULE module){
    if(!module)return NULL;
    BYTE *base=(BYTE*)module;IMAGE_DOS_HEADER *dos=(IMAGE_DOS_HEADER*)base;
    if(dos->e_magic!=IMAGE_DOS_SIGNATURE)return NULL;
    IMAGE_NT_HEADERS32 *nt=(IMAGE_NT_HEADERS32*)(base+dos->e_lfanew);
    return nt->Signature==IMAGE_NT_SIGNATURE&&nt->OptionalHeader.Magic==IMAGE_NT_OPTIONAL_HDR32_MAGIC?nt:NULL;
}
typedef BOOL (*ImportFn)(void **target,const char *dll,const char *name,uint32_t ordinal,unsigned module);
static unsigned imports(HMODULE module,unsigned id,ImportFn action){
    IMAGE_NT_HEADERS32 *nt=headers(module);if(!nt)return 0;
    BYTE *base=(BYTE*)module;DWORD size=nt->OptionalHeader.SizeOfImage;unsigned count=0;
    IMAGE_DATA_DIRECTORY dir=nt->OptionalHeader.DataDirectory[IMAGE_DIRECTORY_ENTRY_IMPORT];
    if(!dir.VirtualAddress||dir.VirtualAddress>=size||dir.Size>size-dir.VirtualAddress)return 0;
    for(DWORD n=0;n+sizeof(IMAGE_IMPORT_DESCRIPTOR)<=dir.Size;n+=sizeof(IMAGE_IMPORT_DESCRIPTOR)){
        IMAGE_IMPORT_DESCRIPTOR *d=(IMAGE_IMPORT_DESCRIPTOR*)(base+dir.VirtualAddress+n);
        if(!d->Name)break;
        if(!d->OriginalFirstThunk||!d->FirstThunk||d->Name>=size-1)continue;
        const char *dll=(const char*)base+d->Name;
        for(DWORD j=0;j<size/4;j++){
            ULONGLONG a=(ULONGLONG)d->OriginalFirstThunk+j*4,b=(ULONGLONG)d->FirstThunk+j*4;
            if(a+4>size||b+4>size)break;
            DWORD rva=*(DWORD*)(base+(DWORD)a);if(!rva)break;
            BOOL by_ordinal=IMAGE_SNAP_BY_ORDINAL32(rva);
            if(!by_ordinal&&(rva>=size||size-rva<64))continue;
            if(action((void**)(base+(DWORD)b),dll,by_ordinal?NULL:(const char*)base+rva+2,by_ordinal?IMAGE_ORDINAL32(rva):0,id))count++;
        }
    }
    return count;
}

typedef HRESULT (WINAPI *CreateInstance)(REFCLSID,IUnknown*,DWORD,REFIID,void**);
static CreateInstance loader_create,ffxi_create;
static const CLSID entry_class={0x989d790d,0x6236,0x11d4,{0x80,0xe9,0,0x10,0x5a,0x81,0xe8,0x90}};
static const CLSID main_class={0x1027dc46,0x750d,0x4b1f,{0x88,0x34,0x1d,0x25,0xb8,0xbe,0xba,0xb8}};
static HRESULT WINAPI observed_create(REFCLSID,IUnknown*,DWORD,REFIID,void**);
static HRESULT WINAPI observed_ffxi_create(REFCLSID,IUnknown*,DWORD,REFIID,void**);
static BOOL observe_loader(void **target,const char *dll,const char *name,uint32_t ordinal,unsigned module){
    (void)dll;(void)ordinal;(void)module;
    if(!name||strcmp(name,"CoCreateInstance")||*target==(void*)observed_create)return FALSE;
    loader_create=(CreateInstance)*target;return redirect(target,(void*)observed_create);
}
static BOOL observe_ffxi(void **target,const char *dll,const char *name,uint32_t ordinal,unsigned module){
    (void)dll;(void)ordinal;(void)module;
    if(!name||strcmp(name,"CoCreateInstance")||*target==(void*)observed_ffxi_create)return FALSE;
    ffxi_create=(CreateInstance)*target;return redirect(target,(void*)observed_ffxi_create);
}
static HRESULT finish_create(CreateInstance next,REFCLSID cls,IUnknown *outer,DWORD context,REFIID iid,void **out){
    HRESULT hr=next(cls,outer,context,iid,out);DWORD error=GetLastError();
    if(SUCCEEDED(hr)&&out&&*out){
        if(IsEqualGUID(cls,&entry_class))imports(GetModuleHandleW(L"FFXi.dll"),0,observe_ffxi);
        else if(IsEqualGUID(cls,&main_class)){
            HMODULE core=GetModuleHandleW(L"polcore.dll");
            game_ready(GetModuleHandleW(L"FFXiMain.dll"),core?core:GetModuleHandleW(L"polcoreeu.dll"),GetModuleHandleW(L"FFXi.dll"));
        }
    }
    SetLastError(error);return hr;
}
static HRESULT WINAPI observed_create(REFCLSID cls,IUnknown *outer,DWORD context,REFIID iid,void **out){
    return finish_create(loader_create,cls,outer,context,iid,out);
}
static HRESULT WINAPI observed_ffxi_create(REFCLSID cls,IUnknown *outer,DWORD context,REFIID iid,void **out){
    return finish_create(ffxi_create,cls,outer,context,iid,out);
}
static void watch_loader(void){imports(GetModuleHandleW(NULL),0,observe_loader);}

/* Maps a file that the supervisor created at its full size; never creates or grows one. */
static void *map_shared(const WCHAR *variable,DWORD bytes){
    WCHAR path[MAX_PATH];DWORD n=GetEnvironmentVariableW(variable,path,MAX_PATH);
    if(!n||n>=MAX_PATH)return NULL;
    HANDLE file=CreateFileW(path,GENERIC_READ|GENERIC_WRITE,FILE_SHARE_READ|FILE_SHARE_WRITE,NULL,OPEN_EXISTING,0,NULL);
    if(file==INVALID_HANDLE_VALUE)return NULL;
    LARGE_INTEGER size;HANDLE map=NULL;void *view=NULL;
    if(GetFileSizeEx(file,&size)&&size.QuadPart==(LONGLONG)bytes)map=CreateFileMappingW(file,NULL,PAGE_READWRITE,0,0,NULL);
    if(map){view=MapViewOfFile(map,FILE_MAP_ALL_ACCESS,0,0,bytes);CloseHandle(map);}
    CloseHandle(file);return view;
}
#endif
