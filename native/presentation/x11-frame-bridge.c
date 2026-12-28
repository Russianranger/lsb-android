#define _POSIX_C_SOURCE 200809L
#include "frame.h"
#include "transfer.h"
#include "capture-pacing.h"
#include "capture-wait.h"
#include <X11/Xlib.h>
#include <X11/Xutil.h>
#include <X11/extensions/XShm.h>
#include <X11/extensions/Xfixes.h>
#include <X11/extensions/Xdamage.h>
#include <sys/ipc.h>
#include <sys/shm.h>
#include <sys/socket.h>
#include <sys/un.h>
#include <sys/stat.h>
#include <arpa/inet.h>
#include <unistd.h>
#include <signal.h>
#include <errno.h>
#include <stdio.h>
#include <stdlib.h>
#include <time.h>
#include <sys/time.h>
#include <sys/mman.h>
#include <sys/file.h>
#include <fcntl.h>
#include <stdatomic.h>

static int xerror;
static int poll_metadata;
static int error_handler(Display *d,XErrorEvent *e){(void)d;xerror=e->error_code;return 0;}
static uint64_t now_ns(void){struct timespec t;clock_gettime(CLOCK_MONOTONIC,&t);return (uint64_t)t.tv_sec*1000000000+t.tv_nsec;}
struct frame_stats {
    uint64_t since,frames,capture_ns,send_ns,pace_ns,calls,bytes,requests,captures,idle,duplicates;
    uint64_t query_ns,max_query_ns,cursor_ns,max_capture_ns,geometry_queries,pointer_queries,cursor_queries,resize_events,cursor_events,hidden_pointer_skips;
    uint64_t event_requests,event_waits,event_wakes,event_wait_ns,heartbeats;
};
static void report(struct frame_stats *s,int final){
    uint64_t now=now_ns();if(!s->requests||(!final&&now-s->since<5000000000ull))return;
    double frames=s->frames?(double)s->frames:1,requests=(double)s->requests,captures=s->captures?(double)s->captures:1;
    fprintf(stderr,"{\"transport\":\"shared-file-v1\",\"frames\":%llu,\"seconds\":%.3f,\"capture_ms_per_frame\":%.3f,\"send_ms_per_frame\":%.3f,\"pacing_ms_per_request\":%.3f,\"send_calls_per_frame\":%.3f,\"mapped_bytes_per_frame\":%.0f,\"requests\":%llu,\"captures\":%llu,\"idle_skips\":%llu,\"duplicate_skips\":%llu,\"metadata_policy\":\"%s\",\"metadata_query_ms_per_request\":%.3f,\"max_metadata_query_ms\":%.3f,\"cursor_fetch_ms\":%.3f,\"max_capture_ms\":%.3f,\"geometry_queries\":%llu,\"pointer_queries\":%llu,\"cursor_queries\":%llu,\"resize_events\":%llu,\"cursor_events\":%llu,\"hidden_pointer_skips\":%llu,\"capture_request_policy\":\"%s\",\"event_waits\":%llu,\"event_wakes\":%llu,\"event_wait_ms_per_request\":%.3f,\"idle_heartbeats\":%llu}\n",
        (unsigned long long)s->frames,(now-s->since)/1e9,s->capture_ns/1e6/captures,s->send_ns/1e6/frames,s->pace_ns/1e6/requests,s->calls/frames,s->bytes/frames,
        (unsigned long long)s->requests,(unsigned long long)s->captures,(unsigned long long)s->idle,(unsigned long long)s->duplicates,
        poll_metadata?"poll":"events",s->query_ns/1e6/requests,s->max_query_ns/1e6,s->cursor_ns/1e6,s->max_capture_ns/1e6,
        (unsigned long long)s->geometry_queries,(unsigned long long)s->pointer_queries,(unsigned long long)s->cursor_queries,
        (unsigned long long)s->resize_events,(unsigned long long)s->cursor_events,(unsigned long long)s->hidden_pointer_skips,
        s->event_requests==s->requests?"xdamage_wait":s->event_requests?"mixed":"poll_ticks",
        (unsigned long long)s->event_waits,(unsigned long long)s->event_wakes,s->event_wait_ns/1e6/requests,(unsigned long long)s->heartbeats);fflush(stderr);
    memset(s,0,sizeof(*s));s->since=now;
}
static int wait_capture(uint64_t deadline){
    struct timespec target={.tv_sec=(time_t)(deadline/1000000000ull),.tv_nsec=(long)(deadline%1000000000ull)};
    int result;do{result=clock_nanosleep(CLOCK_MONOTONIC,TIMER_ABSTIME,&target,NULL);}while(result==EINTR);
    return result;
}
static int unchanged(int fd,uint32_t *header,int shared,struct frame_stats *stats){
    uint32_t wire[8];header[4]=0;header[6]=0;header[7]=2u|(unsigned)shared;
    for(int i=0;i<8;i++)wire[i]=htonl(header[i]);
    uint64_t calls=0;int result=lsb_send_all(fd,wire,sizeof(wire),&calls);report(stats,0);return result;
}
static void cursor(XImage *image,const XFixesCursorImage *c,int x,int y){
    if(!c)return;
    /* Image/hotspot are cached; position always comes from this poll. */
    int left=x-c->xhot,top=y-c->yhot;
    for(unsigned y=0;y<c->height;y++)for(unsigned x=0;x<c->width;x++){
        int px=left+(int)x,py=top+(int)y;if(px<0||py<0||px>=image->width||py>=image->height)continue;
        uint32_t p=(uint32_t)c->pixels[y*c->width+x],alpha=p>>24;if(!alpha)continue;
        uint32_t *dst=(uint32_t *)(image->data+py*image->bytes_per_line)+px,v=*dst,result=0;
        for(unsigned shift=0;shift<24;shift+=8){unsigned value=((p>>shift)&255)+(((v>>shift)&255)*(255-alpha)+127)/255;result|=(value>255?255:value)<<shift;}
        *dst=result;
    }
}
static int cursor_visible(const XFixesCursorImage *c){
    if(!c)return 1; /* Unknown image: retain the conservative live query. */
    for(size_t i=0;i<(size_t)c->width*c->height;i++)if((uint32_t)c->pixels[i]>>24)return 1;
    return 0;
}
int main(int argc,char **argv){
    signal(SIGPIPE,SIG_IGN);
    if(argc<4||argc>6){fprintf(stderr,"Usage: x11-frame-bridge socket framebuffer fps [--no-shm] [--poll-metadata]\n");return 2;}
    int no_shm=0;
    for(int i=4;i<argc;i++){
        if(!strcmp(argv[i],"--no-shm")&&!no_shm)no_shm=1;
        else if(!strcmp(argv[i],"--poll-metadata")&&!poll_metadata)poll_metadata=1;
        else return 2;
    }
    int fps=atoi(argv[3]);if(fps!=30&&fps!=60&&fps!=120)return 2; /* the most captures per second */
    signal(SIGPIPE,SIG_IGN);XSetErrorHandler(error_handler);
    Display *d=XOpenDisplay(NULL);if(!d){fprintf(stderr,"No X display\n");return 3;}
    int fixes_event,fixes_error;if(!XFixesQueryExtension(d,&fixes_event,&fixes_error)){fprintf(stderr,"XFixes cursor capture required\n");return 3;}
    struct sockaddr_un addr={.sun_family=AF_UNIX};if(strlen(argv[1])>=sizeof(addr.sun_path))return 2;strcpy(addr.sun_path,argv[1]);
    int mapfd=open(argv[2],O_RDWR|O_CREAT|O_NOFOLLOW,0600);
    struct stat st;
    if(mapfd<0||fstat(mapfd,&st)||!S_ISREG(st.st_mode)||flock(mapfd,LOCK_EX|LOCK_NB))return 4;
    if(fchmod(mapfd,0600)||ftruncate(mapfd,LSB_MAX_PIXELS*4))return 4;
    unsigned char *mapped=mmap(NULL,LSB_MAX_PIXELS*4,PROT_READ|PROT_WRITE,MAP_SHARED,mapfd,0);
    if(mapped==MAP_FAILED)return 4;
    int listener=socket(AF_UNIX,SOCK_STREAM,0);if(listener<0)return 4;
    umask(0077);unlink(argv[1]);if(bind(listener,(struct sockaddr *)&addr,sizeof(addr))||chmod(argv[1],0600)||listen(listener,1))return 4;
    int damage_event=0,damage_error=0,damage_ready=XDamageQueryExtension(d,&damage_event,&damage_error);
    Window screen=DefaultRootWindow(d);
    Damage damage=damage_ready?XDamageCreate(d,screen,XDamageReportNonEmpty):0;
    XFixesSelectCursorInput(d,screen,XFixesDisplayCursorNotifyMask);
    XSelectInput(d,screen,StructureNotifyMask);
    fprintf(stderr,"Change tracking: %s; exact pixel comparison enabled\n",damage_ready?"XDamage":"periodic capture fallback");
    uint32_t sequence=0;fprintf(stderr,"LSB native Surface bridge ready, cap=%d; X11 readback retained\n",fps);fflush(stderr);
    for(;;){
        int fd=accept(listener,NULL,NULL);if(fd<0){if(errno==EINTR)continue;break;}
        struct timeval timeout={.tv_sec=5};setsockopt(fd,SOL_SOCKET,SO_SNDTIMEO,&timeout,sizeof(timeout));
        XImage *image=NULL;XShmSegmentInfo shm={.shmid=-1};int shared=0,lastw=0,lasth=0;uint64_t last=0,next_capture=0;
        int published=0,geometry_dirty=1,cursor_dirty=1,cursor_shown=1;
        XWindowAttributes a={0};XFixesCursorImage *cursor_image=NULL;
        uint64_t last_capture=0;int pointer_x=-1,pointer_y=-1;struct frame_stats stats={.since=now_ns()};
        unsigned char request;
        while(recv(fd,&request,1,0)==1&&(request==1||request==2)){
            /* Byte 1 preserves the old polling path for an in-place comparison.
             * Byte 2 waits for XDamage when the cursor is known transparent. */
            int event_request=request==2;
            uint64_t interval=1000000000u/(unsigned)fps,request_started=now_ns();
            if(!event_request){
                uint64_t elapsed=request_started-last,pacing=now_ns();
                if(last&&elapsed<interval){struct timespec wait={.tv_nsec=(long)(interval-elapsed)};while(nanosleep(&wait,&wait)&&errno==EINTR){}}
                stats.pace_ns+=now_ns()-pacing;last=now_ns();
            }
            stats.requests++;stats.event_requests+=(unsigned)event_request;
            uint64_t querying=now_ns(),query_total=0,capture_deadline=0;
            int ready=!event_request,paced=0,disconnected=0,heartbeat=0;
            Window root,child;int rx=pointer_x,ry=pointer_y,wx=0,wy=0;unsigned mask=0;
            /* Drain notifications before deciding whether position is needed.
             * XPending flushes and reads queued events without a round trip.
             * A transparent cursor cannot change pixels by moving. */
            int event_dirty=0;
            int queried=0;
drain_events:
            while(XPending(d)){
                XEvent event;XNextEvent(d,&event);
                if(damage_ready&&event.type==damage_event+XDamageNotify)event_dirty=1;
                if(event.type==ConfigureNotify&&event.xconfigure.window==screen){geometry_dirty=1;stats.resize_events++;}
                if(event.type==fixes_event+XFixesCursorNotify){
                    const XFixesCursorNotifyEvent *changed=(const XFixesCursorNotifyEvent *)&event;
                    if(!cursor_image||changed->cursor_serial!=cursor_image->cursor_serial)cursor_dirty=1;
                    stats.cursor_events++;
                }
            }
            if(!ready){
                uint64_t now=now_ns();
                int fallback=!damage_ready||poll_metadata||cursor_shown;
                int dirty=!published||geometry_dirty||event_dirty||cursor_dirty;
                uint64_t periodic=last_capture+2000000000ull;
                uint64_t deadline=request_started+100000000ull;
                if(periodic<deadline)deadline=periodic;
                if(!fallback&&!dirty&&now<deadline){
                    query_total+=now-querying;
                    uint64_t waiting=now_ns();stats.event_waits++;
                    int wake=lsb_capture_wait_event(ConnectionNumber(d),fd,deadline);stats.event_wait_ns+=now_ns()-waiting;
                    querying=now_ns();
                    if(wake<0){disconnected=1;goto request_done;}
                    if(wake>0)stats.event_wakes++;
                    goto drain_events;
                }
                ready=1;heartbeat=!fallback&&!dirty&&now<periodic;
                if(!heartbeat){
                    query_total+=now_ns()-querying;
                    uint64_t pacing=now_ns();capture_deadline=lsb_capture_deadline(next_capture,pacing,interval);
                    if(wait_capture(capture_deadline)){disconnected=1;goto request_done;}
                    stats.pace_ns+=now_ns()-pacing;paced=1;querying=now_ns();
                    /* A resize/cursor event may have arrived while capped. */
                    goto drain_events;
                }
            }
            if(!queried&&(poll_metadata||cursor_shown||cursor_dirty)){
                XQueryPointer(d,screen,&root,&child,&rx,&ry,&wx,&wy,&mask);stats.pointer_queries++;queried=1;
                /* The reply may bring additional preceding notifications. */
                goto drain_events;
            }
            if(!queried)stats.hidden_pointer_skips++;
            if(geometry_dirty||poll_metadata){
                stats.geometry_queries++;if(!XGetWindowAttributes(d,screen,&a))break;geometry_dirty=0;
            }
            uint64_t query_ns=query_total+now_ns()-querying;stats.query_ns+=query_ns;if(query_ns>stats.max_query_ns)stats.max_query_ns=query_ns;
            uint32_t header[8]={LSB_MAGIC,(uint32_t)a.width,(uint32_t)a.height,(uint32_t)a.width*4,0,++sequence,(uint32_t)a.width*a.height*4,0};
            if(!lsb_frame_valid(header))break;
            int resized=a.width!=lastw||a.height!=lasth;
            int dirty=!published||resized||event_dirty||cursor_dirty||rx!=pointer_x||ry!=pointer_y;
            pointer_x=rx;pointer_y=ry;
            if(damage_ready&&!dirty&&now_ns()-last_capture<2000000000ull){
                if(paced)next_capture=lsb_capture_next(capture_deadline,now_ns(),interval);
                stats.idle++;stats.heartbeats+=(unsigned)heartbeat;
                if(unchanged(fd,header,shared,&stats))break;
                continue;
            }
            if(damage_ready)XDamageSubtract(d,damage,None,None);

            if(image&&(a.width!=lastw||a.height!=lasth)){if(shared){XShmDetach(d,&shm);XSync(d,False);shmdt(shm.shmaddr);image->data=NULL;}XDestroyImage(image);image=NULL;shared=0;}
            if(!image){
                lastw=a.width;lasth=a.height;xerror=0;
                const char *reason=no_shm?"disabled by diagnostic --no-shm":"MIT-SHM extension unavailable";int reason_errno=0,reason_xerror=0;
                if(!no_shm&&XShmQueryExtension(d)){
                    reason="XShmCreateImage failed";
                    image=XShmCreateImage(d,a.visual,(unsigned)a.depth,ZPixmap,NULL,&shm,(unsigned)a.width,(unsigned)a.height);
                    if(image){
                        shm.shmid=shmget(IPC_PRIVATE,(size_t)image->bytes_per_line*image->height,IPC_CREAT|0600);
                        if(shm.shmid<0){reason="shmget failed";reason_errno=errno;}
                        else{
                            shm.shmaddr=shmat(shm.shmid,NULL,0);shm.readOnly=False;
                            if(shm.shmaddr==(char *)-1){reason="shmat failed";reason_errno=errno;}
                            else{
                                image->data=shm.shmaddr;shared=XShmAttach(d,&shm);XSync(d,False);
                                if(xerror)shared=0;
                                if(!shared){reason="XShmAttach failed";reason_xerror=xerror;shmdt(shm.shmaddr);image->data=NULL;}
                            }
                            shmctl(shm.shmid,IPC_RMID,NULL);
                        }
                        if(!shared){image->data=NULL;XDestroyImage(image);image=NULL;}
                    }
                }
                fprintf(stderr,"Capture mode: %s; %dx%d; reason=%s; errno=%d; xerror=%d\n",shared?"MIT-SHM":"XGetImage",a.width,a.height,shared?"shared memory attached":reason,reason_errno,reason_xerror);fflush(stderr);
            }
            uint64_t capture=now_ns();last_capture=capture;if(paced)next_capture=lsb_capture_next(capture_deadline,capture,interval);stats.captures++;xerror=0;
            if(shared){if(!XShmGetImage(d,DefaultRootWindow(d),image,0,0,AllPlanes))break;}
            else {if(image)XDestroyImage(image);image=XGetImage(d,DefaultRootWindow(d),0,0,(unsigned)a.width,(unsigned)a.height,AllPlanes,ZPixmap);}
            if(!image||xerror||image->bits_per_pixel!=32||image->byte_order!=LSBFirst||image->red_mask!=0xff0000||image->green_mask!=0xff00||image->blue_mask!=0xff)break;
            if(cursor_dirty||poll_metadata){
                uint64_t fetching=now_ns();XFixesCursorImage *next=XFixesGetCursorImage(d);
                stats.cursor_ns+=now_ns()-fetching;stats.cursor_queries++;
                if(cursor_image)XFree(cursor_image);
                cursor_image=next;cursor_dirty=next==NULL;
                cursor_shown=cursor_visible(next);
            }
            cursor(image,cursor_image,rx,ry);if(xerror)break;
            uint64_t captured=now_ns();header[4]=(uint32_t)((captured-capture)/1000);header[7]=(uint32_t)shared;
            uint32_t wire[8];for(int i=0;i<8;i++)wire[i]=htonl(header[i]);
            stats.capture_ns+=captured-capture;
            if(captured-capture>stats.max_capture_ns)stats.max_capture_ns=captured-capture;
            /* The consumer maps pixels read-only and returns ownership with
             * each request. The published mapping is already our last frame;
             * compare against it instead of keeping a second full-frame copy.
             * Reconnects and size changes must always publish a complete frame. */
            int identical=!resized&&published;
            if(identical)for(uint32_t y=0;y<header[2];y++)if(memcmp(mapped+(size_t)y*header[3],image->data+(size_t)y*image->bytes_per_line,header[3])){identical=0;break;}
            if(identical){stats.duplicates++;if(unchanged(fd,header,shared,&stats))break;continue;}
            uint64_t sending=now_ns(),calls=0;
            /* The request grants exclusive write ownership. Publish pixels before
             * the header; the consumer requests again after its private copy. */
            for(uint32_t y=0;y<header[2];y++)memcpy(mapped+(size_t)y*header[3],image->data+(size_t)y*image->bytes_per_line,header[3]);
            published=1;
            atomic_thread_fence(memory_order_release);
            if(lsb_send_all(fd,wire,sizeof(wire),&calls))break;
            stats.frames++;stats.send_ns+=now_ns()-sending;stats.calls+=calls;stats.bytes+=header[6];report(&stats,0);
request_done:
            if(disconnected)break;
        }
        if(image){if(shared){XShmDetach(d,&shm);XSync(d,False);shmdt(shm.shmaddr);image->data=NULL;}XDestroyImage(image);}
        if(cursor_image)XFree(cursor_image);
        report(&stats,1);close(fd);
    }
    if(damage_ready)XDamageDestroy(d,damage);
    close(listener);unlink(argv[1]);munmap(mapped,LSB_MAX_PIXELS*4);close(mapfd);XCloseDisplay(d);return 0;
}
