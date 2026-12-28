/* Runs the profiler against the synthetic game module and leaves its report in
 * the given file: frame-profile-check.exe <report> <c|g|n> <seconds> */
#include <windows.h>
#include <stdio.h>
static int (WINAPI *checks)(void);
static DWORD WINAPI beside(void *unused){(void)unused;return (DWORD)checks();}
int wmain(int argc,WCHAR **argv){
    if(argc!=4)return 2;
    HMODULE game=LoadLibraryW(L"frame-profile-game.dll");if(!game){printf("game module: error %lu\n",GetLastError());return 3;}
    SetEnvironmentVariableW(L"LSB_FRAME_PROFILE",argv[1]);
    HMODULE profile=LoadLibraryW(L"frame-profile.dll");if(!profile){printf("profiler: error %lu\n",GetLastError());return 4;}
    void (WINAPI *attach)(HMODULE,HMODULE)=(void*)GetProcAddress(profile,"LsbFrameProfileModules");
    void (WINAPI *publish)(void)=(void*)GetProcAddress(profile,"LsbFrameProfilePublish");
    checks=(void*)GetProcAddress(game,"game_checks");
    unsigned (WINAPI *devices)(void)=(void*)GetProcAddress(game,"game_devices");
    unsigned (WINAPI *loop)(int,int)=(void*)GetProcAddress(game,"game_loop");
    if(!attach||!publish||!checks||!devices||!loop)return 5;
    /* Everything runs without the profiler first: same results, or no pass. */
    int before=checks();unsigned plain=devices();attach(game,NULL);
    int after=checks();DWORD other=99;HANDLE thread=CreateThread(NULL,0,beside,NULL,0,NULL);
    WaitForSingleObject(thread,30000);GetExitCodeThread(thread,&other);CloseHandle(thread);
    unsigned wrapped=devices(),frames=loop(argv[2][0],_wtoi(argv[3]));publish();
    printf("checks %d %d %lu devices %x %x frames %u\n",before,after,other,plain,wrapped,frames);fflush(stdout);
    return before?10+before:after?30+after:other?50+(int)other:plain!=wrapped||wrapped>=0x100?7:frames?0:6;
}
