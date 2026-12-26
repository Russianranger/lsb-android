/* A stand-in for xiloader and Final Fantasy XI, for testing the Steam Deck launcher without game files.
 * It takes the loader's command line, looks for the world's sign-in port, prints the loader's words, and then opens
 * a Direct3D 8 window of the class and size that the game would use. It writes what it sees to Z:\session\stand-in.json:
 * the size, the focus, the keyboard, the controller, the sound and the settings that the launcher put into the registry.
 * It ends with Escape, or when D:\stand-in-quit appears. */
#ifndef UNICODE
#define UNICODE
#endif
#define _UNICODE
#define COBJMACROS
#include <winsock2.h>
#include <windows.h>
#include <d3d8.h>
#include <dsound.h>
#include <math.h>
#include <stdio.h>
#include <string.h>
#include <xinput.h>

static unsigned width=640,height=480,frames,keys,gained,lost,buttons,pads;
static BOOL active,done;static WCHAR last_key;

static LRESULT CALLBACK messages(HWND window,UINT message,WPARAM a,LPARAM b){
    if(message==WM_ACTIVATEAPP){if(a&&!active)gained++;if(!a&&active)lost++;active=a!=0;}
    if(message==WM_KEYDOWN){keys++;last_key=(WCHAR)a;if(a==VK_ESCAPE)done=TRUE;}
    if(message==WM_CLOSE)done=TRUE;
    return DefWindowProcW(window,message,a,b);
}
static DWORD number(HKEY key,const WCHAR *name){DWORD value=0,size=4;return RegQueryValueExW(key,name,NULL,NULL,(BYTE*)&value,&size)?0:value;}
static void text(HKEY key,const char *name,char *value,DWORD size){if(RegQueryValueExA(key,name,NULL,NULL,(BYTE*)value,&size))*value=0;}

static BOOL port_open(void){
    WSADATA data;WSAStartup(MAKEWORD(2,2),&data);SOCKET s=socket(AF_INET,SOCK_STREAM,0);
    struct sockaddr_in to={.sin_family=AF_INET,.sin_port=htons(54231)};to.sin_addr.s_addr=htonl(INADDR_LOOPBACK);
    BOOL open=connect(s,(struct sockaddr*)&to,sizeof(to))==0;closesocket(s);return open;
}
/* A quiet tone through DirectSound, as the game plays its music. Returns NULL where there is no sound. */
static IDirectSoundBuffer *hum(HWND window){
    static BYTE tone[44100*4];
    HMODULE library=LoadLibraryW(L"dsound.dll");HRESULT (WINAPI *create)(const GUID*,IDirectSound8**,IUnknown*)=library?(void*)GetProcAddress(library,"DirectSoundCreate8"):NULL;
    IDirectSound8 *sound=NULL;IDirectSoundBuffer *buffer=NULL;void *part=NULL;DWORD size=0;
    if(!create||FAILED(create(NULL,&sound,NULL))||FAILED(IDirectSound8_SetCooperativeLevel(sound,window,DSSCL_PRIORITY)))return NULL;
    WAVEFORMATEX format={WAVE_FORMAT_PCM,2,44100,44100*4,4,16,0};
    DSBUFFERDESC about={.dwSize=sizeof(about),.dwFlags=DSBCAPS_GLOBALFOCUS|DSBCAPS_GETCURRENTPOSITION2,.dwBufferBytes=sizeof(tone),.lpwfxFormat=&format};
    for(int i=0;i<44100;i++){short value=(short)(2000*sin(i*2*3.14159265*440/44100));memcpy(tone+i*4,&value,2);memcpy(tone+i*4+2,&value,2);}
    if(FAILED(IDirectSound8_CreateSoundBuffer(sound,&about,&buffer,NULL)))return NULL;
    if(FAILED(IDirectSoundBuffer_Lock(buffer,0,0,&part,&size,NULL,NULL,DSBLOCK_ENTIREBUFFER)))return NULL;
    memcpy(part,tone,size);IDirectSoundBuffer_Unlock(buffer,part,size,NULL,0);
    return FAILED(IDirectSoundBuffer_Play(buffer,0,0,DSBPLAY_LOOPING))?NULL:buffer;
}
/* The launcher looks for the loader's options in the file before it runs it. */
static const char *volatile options[]={"--server","--username","--password","--lang"};
int wmain(int argc,WCHAR **argv){
    if(argc==2&&!wcscmp(argv[1],L"--help"))for(int i=0;i<4;i++)puts(options[i]);
    const WCHAR *user=L"";for(int i=1;i+1<argc;i++)if(!wcscmp(argv[i],L"--username")||!wcscmp(argv[i],L"--user"))user=argv[i+1];
    if(!port_open()){puts("[12/26/26 01:00:00] Failed to connect to server!");fflush(stdout);return 1;}
    if(!*user){puts("[12/26/26 01:00:00] Failed to login. Invalid username or password.");fflush(stdout);return 0;}
    puts("Successfully logged in. Launching FINAL FANTASY XI.");fflush(stdout);
    HKEY key;char mode[32]="",layout[128]="";DWORD back=0,sounds=0,menu=0;
    if(!RegOpenKeyExW(HKEY_LOCAL_MACHINE,L"Software\\PlayOnlineUS\\SquareEnix\\FinalFantasyXI",0,KEY_QUERY_VALUE|KEY_WOW64_32KEY,&key)){
        width=number(key,L"0001");height=number(key,L"0002");back=number(key,L"0003");sounds=number(key,L"0029");menu=number(key,L"0037");
        text(key,"padmode000",mode,sizeof(mode));text(key,"padsin000",layout,sizeof(layout));RegCloseKey(key);
    }
    if(!width||!height){width=640;height=480;}
    WNDCLASSW kind={.lpfnWndProc=messages,.hInstance=GetModuleHandleW(NULL),.lpszClassName=L"FFXiClass",.hCursor=LoadCursorW(NULL,IDC_ARROW)};RegisterClassW(&kind);
    RECT r={0,0,(LONG)width,(LONG)height};AdjustWindowRect(&r,WS_OVERLAPPEDWINDOW,FALSE);
    HWND window=CreateWindowW(L"FFXiClass",L"FINAL FANTASY XI",WS_OVERLAPPEDWINDOW|WS_VISIBLE,0,0,r.right-r.left,r.bottom-r.top,NULL,NULL,kind.hInstance,NULL);
    if(!window)return 97;
    SetForegroundWindow(window);
    IDirect3D8 *d3d=Direct3DCreate8(D3D_SDK_VERSION);IDirect3DDevice8 *device=NULL;
    D3DPRESENT_PARAMETERS show={.BackBufferWidth=width,.BackBufferHeight=height,.BackBufferFormat=D3DFMT_X8R8G8B8,.BackBufferCount=1,.SwapEffect=D3DSWAPEFFECT_DISCARD,.hDeviceWindow=window,.Windowed=TRUE};
    if(!d3d||FAILED(IDirect3D8_CreateDevice(d3d,0,D3DDEVTYPE_HAL,window,D3DCREATE_HARDWARE_VERTEXPROCESSING,&show,&device)))return 98;
    HMODULE x=LoadLibraryW(L"xinput1_3.dll");DWORD (WINAPI *state)(DWORD,XINPUT_STATE*)=x?(void*)GetProcAddress(x,"XInputGetState"):NULL;
    IDirectSoundBuffer *music=hum(window);DWORD heard=0;
    ULONGLONG begun=GetTickCount64(),told=0;
    while(!done&&GetTickCount64()-begun<900000){
        MSG message;while(PeekMessageW(&message,NULL,0,0,PM_REMOVE)){TranslateMessage(&message);DispatchMessageW(&message);}
        unsigned wave=(unsigned)(GetTickCount64()/12)%256;if(wave>127)wave=255-wave;
        IDirect3DDevice8_Clear(device,0,NULL,D3DCLEAR_TARGET,active?D3DCOLOR_XRGB(20,40+wave/2,90+wave/2):D3DCOLOR_XRGB(70,70,70),1,0);
        D3DRECT box={(LONG)width/2-100,(LONG)height/2-100+(LONG)wave/4,(LONG)width/2+100,(LONG)height/2+100+(LONG)wave/4};
        IDirect3DDevice8_Clear(device,1,&box,D3DCLEAR_TARGET,D3DCOLOR_XRGB(230,200,120),1,0);
        IDirect3DDevice8_Present(device,NULL,NULL,NULL,NULL);frames++;
        if(state){pads=0;for(DWORD i=0;i<4;i++){XINPUT_STATE now;if(!state(i,&now)){pads++;buttons|=now.Gamepad.wButtons;}}}
        if(GetTickCount64()-told>=250){
            DWORD place=0;if(music&&SUCCEEDED(IDirectSoundBuffer_GetCurrentPosition(music,&place,NULL))&&place)heard++;
            told=GetTickCount64();FILE *f=_wfopen(L"Z:\\session\\stand-in.new",L"wb");
            if(f){
                fprintf(f,"{\"width\":%u,\"height\":%u,\"background\":%lu,\"menu\":%lu,\"sounds\":%lu,\"padmode\":\"%s\",\"padlayout\":\"%s\",\"frames\":%u,\"fps\":%.1f,\"active\":%s,\"gained\":%u,\"lost\":%u,\"keys\":%u,\"last_key\":%u,\"pads\":%u,\"buttons\":%u,\"heard\":%lu}\n",
                    width,height,(unsigned long)back,(unsigned long)menu,(unsigned long)sounds,mode,layout,frames,frames*1000.0/(double)(GetTickCount64()-begun+1),active?"true":"false",gained,lost,keys,(unsigned)last_key,pads,buttons,(unsigned long)heard);
                fclose(f);MoveFileExW(L"Z:\\session\\stand-in.new",L"Z:\\session\\stand-in.json",MOVEFILE_REPLACE_EXISTING);
            }
            if(GetFileAttributesW(L"D:\\stand-in-quit")!=INVALID_FILE_ATTRIBUTES)done=TRUE;
        }
        Sleep(15);
    }
    IDirect3DDevice8_Release(device);IDirect3D8_Release(d3d);DestroyWindow(window);puts("Closing...");fflush(stdout);
    return 0;
}
