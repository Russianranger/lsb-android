/* Real window geometry and a partial-failure rollback, no game assets. */
#include <windows.h>
static BOOL fail_position,clamp,refuse_growth;
static BOOL WINAPI position_fixture(HWND w,HWND after,int x,int y,int cx,int cy,UINT flags){
    if(fail_position){fail_position=FALSE;SetLastError(ERROR_ACCESS_DENIED);return FALSE;}
    return SetWindowPos(w,after,x,y,cx,cy,flags);
}
#define SetWindowPos position_fixture
#define wmain bridge_main
#include "../../windows/client-launch.c"
#undef wmain
#undef SetWindowPos
#include <assert.h>
static LRESULT CALLBACK fixture_window(HWND w,UINT message,WPARAM wp,LPARAM lp){
    LRESULT result=DefWindowProcW(w,message,wp,lp);
    /* Hosted Windows desktops may be narrower than 1280. Permit the fixture's
     * requested client size instead of letting creation clamp to that desktop. */
    if(message==WM_GETMINMAXINFO&&!clamp){MINMAXINFO *limits=(MINMAXINFO*)lp;limits->ptMaxTrackSize.x=limits->ptMaxTrackSize.y=8192;}
    if(message==WM_WINDOWPOSCHANGING&&refuse_growth){WINDOWPOS *p=(WINDOWPOS*)lp;if(p->cy>694&&p->cy<732)p->cy=694;}
    return result;
}
static void reset(void){
    window_adjusted=game_window_seen=FALSE;borderless_requested=TRUE;
    borderless_state="not_observed";borderless_error=borderless_rollback_error=0;
    memset(&geometry_before,0,sizeof(geometry_before));memset(&geometry_after,0,sizeof(geometry_after));
    memset(setting_present,0,sizeof(setting_present));memset(setting_values,0,sizeof(setting_values));clamp=refuse_growth=FALSE;
    setting_present[4]=TRUE;setting_values[4]=1;child_pid=GetCurrentProcessId();
}
static HWND make(const WCHAR *cls,int width,int height){
    RECT r={0,0,width,height};DWORD style=WS_OVERLAPPEDWINDOW|WS_VISIBLE,exstyle=WS_EX_CLIENTEDGE;
    assert(AdjustWindowRectEx(&r,style,FALSE,exstyle));
    HWND w=CreateWindowExW(exstyle,cls,L"Fixture",style,7,11,r.right-r.left,r.bottom-r.top,NULL,NULL,GetModuleHandleW(NULL),NULL);
    assert(w);return w;
}
static void same(GameGeometry a,GameGeometry b){
    assert(EqualRect(&a.outer,&b.outer)&&EqualRect(&a.client,&b.client));
    assert(a.origin.x==b.origin.x&&a.origin.y==b.origin.y&&a.style==b.style&&a.exstyle==b.exstyle);
}
int wmain(void){
    SetProcessDPIAware();
    WNDCLASSW cls={0};cls.lpfnWndProc=fixture_window;cls.hInstance=GetModuleHandleW(NULL);cls.lpszClassName=L"FFXiClass";assert(RegisterClassW(&cls));
    for(int small=0;small<2;small++){
        reset();int width=small?960:1280,height=small?540:720;HWND w=make(cls.lpszClassName,width,height);
        window_observation(w,0);assert(game_window_seen&&window_adjusted&&!strcmp(borderless_state,"applied"));
        printf("Geometry requested=%dx%d before=%ldx%ld after=%ldx%ld origin=%ld,%ld\n",width,height,
            geometry_before.client.right,geometry_before.client.bottom,geometry_after.client.right,geometry_after.client.bottom,geometry_after.origin.x,geometry_after.origin.y);fflush(stdout);
        assert(geometry_before.client.right==width&&geometry_before.client.bottom==height);
        assert(!borderless_error&&!borderless_rollback_error);
        assert(geometry_before.origin.x>0&&geometry_before.origin.y>0);
        assert(geometry_after.origin.x==0&&geometry_after.origin.y==0);
        assert(geometry_after.client.right==width&&geometry_after.client.bottom==height);
        assert(geometry_after.outer.left==0&&geometry_after.outer.top==0&&geometry_after.outer.right==width&&geometry_after.outer.bottom==height);
        /* No recurring correction if the game changes its own window later. */
        assert(SetWindowPos(w,NULL,13,17,0,0,SWP_NOSIZE|SWP_NOZORDER|SWP_NOACTIVATE));
        GameGeometry changed,after;assert(game_geometry(w,&changed));window_observation(w,0);assert(game_geometry(w,&after));same(changed,after);
        DestroyWindow(w);
    }
    /* The frame took lines from the configured size, a window that was never
     * near it, one that already matches, and a game that refuses the change. */
    static const struct {int width,height,configured,expected;BOOL refuse;} sizes[]={
        {1280,694,720,720,FALSE},{640,480,720,480,FALSE},{1280,720,720,720,FALSE},{1280,694,720,694,TRUE}};
    for(unsigned n=0;n<sizeof(sizes)/sizeof(sizes[0]);n++){
        reset();setting_present[0]=setting_present[1]=TRUE;setting_values[0]=1280;setting_values[1]=sizes[n].configured;
        HWND w=make(cls.lpszClassName,sizes[n].width,sizes[n].height);refuse_growth=sizes[n].refuse;window_observation(w,0);
        assert(!strcmp(borderless_state,"applied")&&!borderless_error&&!borderless_rollback_error);
        assert(geometry_before.client.bottom==sizes[n].height&&geometry_after.client.right==sizes[n].width&&geometry_after.client.bottom==sizes[n].expected);
        assert(!geometry_after.origin.x&&!geometry_after.origin.y&&!(geometry_after.style&WS_CAPTION));
        refuse_growth=FALSE;DestroyWindow(w);
    }
    /* The device case, where the screen itself clamps a full-screen client area. */
    reset();clamp=TRUE;int screen_width=GetSystemMetrics(SM_CXSCREEN),screen_height=GetSystemMetrics(SM_CYSCREEN);
    setting_present[0]=setting_present[1]=TRUE;setting_values[0]=screen_width;setting_values[1]=screen_height;
    HWND full=make(cls.lpszClassName,screen_width,screen_height);window_observation(full,0);
    printf("Screen %dx%d clamped=%ldx%ld after=%ldx%ld\n",screen_width,screen_height,geometry_before.client.right,geometry_before.client.bottom,
        geometry_after.client.right,geometry_after.client.bottom);fflush(stdout);
    assert(geometry_before.client.bottom<screen_height&&!strcmp(borderless_state,"applied"));
    assert(geometry_after.client.right==screen_width&&geometry_after.client.bottom==screen_height);DestroyWindow(full);
    for(int mode=0;mode<5;mode++){
        reset();HWND w=make(mode==3?L"STATIC":cls.lpszClassName,640,480);GameGeometry before,after;
        assert(game_geometry(w,&before));
        if(mode==0)borderless_requested=FALSE;
        if(mode==1)setting_values[4]=0;
        if(mode==2)child_pid++;
        if(mode==4)fail_position=TRUE;
        window_observation(w,0);assert(game_geometry(w,&after));same(before,after);
        if(mode==4)assert(!strcmp(borderless_state,"failed")&&borderless_error==ERROR_ACCESS_DENIED&&!borderless_rollback_error);
        if(mode==2||mode==3)assert(!game_window_seen&&!window_adjusted);
        DestroyWindow(w);
    }
    reset();HWND w=CreateWindowW(cls.lpszClassName,L"Already borderless",WS_POPUP|WS_VISIBLE,0,0,960,540,NULL,NULL,cls.hInstance,NULL);
    assert(w);window_observation(w,0);assert(!strcmp(borderless_state,"applied"));same(geometry_before,geometry_after);DestroyWindow(w);
    puts("PASS: borderless 720p/540p gets its full configured size back, origin zero, one-time only, owned game window only, opt-out/fullscreen preserved, partial failure restored");
    return 0;
}
