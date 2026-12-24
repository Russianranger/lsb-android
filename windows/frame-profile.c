/* Opt-in, process-local frame stall profiler for one launch.
 *
 * It answers one question: what is the game's main thread doing while a frame
 * takes too long? Every Windows, Direct3D 8, DirectInput and DirectSound call
 * that the game's main thread makes is timed, together with the time spent in
 * the game's own code between two calls.
 *
 * Only pointers are redirected: import slots of the loaded FFXI modules and COM
 * method tables, inside this process. No game instruction or file is changed.
 *
 * The main thread also waits for the game's worker threads, so their slow calls
 * are kept as well, each thread with its own records. Their waits are not: an
 * idle worker does nothing else.
 *
 * What leaves the process: names from import tables, module-relative call
 * sites, counts and durations. Never raw addresses, paths, file contents,
 * window titles, input or account text. A slow call that takes a path records
 * only its shape: a hash, length, folder depth, drive letter and extension.
 *
 * runtime/frame_profile.py reads the result; keep both layouts in step. */
#define COBJMACROS
#include <windows.h>
#include <objbase.h>
#include <stddef.h>
#include <stdint.h>
#include <string.h>
#include <d3d8.h>
#define DIRECTINPUT_VERSION 0x0800
#include <dinput.h>
#include <dsound.h>

#define FP_MAGIC 0x31505346u /* "FSP1" */
#define FP_VERSION 1u
#define FP_SLOTS 1024u
#define FP_SITES 2048u
#define FP_STALLS 512u
#define FP_FRAMES 16384u
#define FP_DEPTH 48u
#define FP_CALLS 5u
#define FP_GAPS 3u
#define FP_HISTOGRAM 128u
#define FP_STALL_MS 48u
#define FP_LONG_MS 250u /* Longer frames are loading, not stalls in play. */
#define FP_SLOW_MS 5u
#define FP_THUNK 32u
#define FP_PAGES 256u
#define FP_OTHERS 1024u      /* slow calls of other threads, newest kept */
#define FP_OTHER_THREADS 64u
#define FP_OTHER_DEPTH 16u

enum {KIND_CALL,KIND_SLEEP,KIND_WAIT,KIND_PRESENT};
enum {AFTER_NONE,AFTER_D3D8,AFTER_DEVICE,AFTER_TEXTURE,AFTER_SURFACE,AFTER_VERTICES,AFTER_INDICES,
      AFTER_INPUT,AFTER_INPUT_DEVICE,AFTER_SOUND,AFTER_SOUND_BUFFER,AFTER_PROCEDURE};
enum {FRAME_NORMAL,FRAME_STALL,FRAME_LONG,FRAME_CLASSES};
enum {MODULE_OTHER,MODULE_MAIN,MODULE_FFXI,MODULE_CORE,MODULES};
enum {STATE_LOADED=1,STATE_MAIN_HOOKED=2,STATE_CORE_HOOKED=4,STATE_DEVICE_HOOKED=8,STATE_INPUT_HOOKED=16,
      STATE_SOUND_HOOKED=32,STATE_FINISHED=64};

/* Fixed little-endian layout; every member is naturally aligned. */
typedef struct {uint32_t slot,where,depth,us,longest,offset,calls,argument;} Call; /* one site, summed over the frame */
typedef struct {uint32_t before_slot,before_where,after_slot,after_where,us,offset;} Gap;
typedef struct {
    uint32_t frame,calls;uint64_t start;uint32_t us,call_us,sleep_us,present_us;
    Call call[FP_CALLS];Gap gap[FP_GAPS];
} Stall;
typedef struct {
    uint32_t slot,where,count,slow;uint64_t total,max,usual,stalled,last_slow,interval; /* ticks; by frame class */
    uint32_t intervals,stalls,shape;uint16_t length;uint8_t drive,depth;char extension[4];uint32_t level;
} Site;
typedef struct {uint32_t slot,where,thread,us;uint64_t start;uint32_t shape;uint16_t length;uint8_t drive,depth;char extension[4];uint32_t level;} OtherCall;
typedef struct {uint8_t module,kind,muted,path;uint32_t ordinal;char dll[20],name[44];} Slot;
typedef struct {
    uint32_t magic,version,size,sequence;
    uint32_t process,thread,state,errors;
    uint64_t tsc_start,qpc_start,tsc_now,qpc_now,qpc_frequency,ticks_per_second;
    uint64_t calls;
    struct {uint64_t frames,whole,call,sleep,wait,present;} of[FRAME_CLASSES]; /* ticks */
    uint32_t slots,sites,frames,stalls,lost_sites,lost_depth,muted,stall_ms,long_ms,others;
    uint32_t frame_ms[FP_HISTOGRAM],work_ms[FP_HISTOGRAM];
    uint16_t frame_times[FP_FRAMES][2]; /* 10 us units: whole frame, work */
    Slot slot[FP_SLOTS];
    Site site[FP_SITES];
    Stall stall[FP_STALLS];
    OtherCall other[FP_OTHERS];
} Report;
_Static_assert(sizeof(Call)==32&&sizeof(Gap)==24&&sizeof(Stall)==264&&sizeof(Site)==88&&sizeof(Slot)==72&&sizeof(OtherCall)==40,"layout");
_Static_assert(offsetof(Report,tsc_start)==32&&offsetof(Report,of)==88&&offsetof(Report,slots)==232&&offsetof(Report,frame_ms)==272,"layout");
_Static_assert(offsetof(Report,frame_times)==1296&&offsetof(Report,slot)==66832,"layout");
_Static_assert(offsetof(Report,site)==140560&&offsetof(Report,stall)==320784&&offsetof(Report,other)==455952&&sizeof(Report)==496912,"layout");

static Report report;
static Report *shared;
static void *targets[FP_SLOTS],*codes[FP_SLOTS];
static uint8_t after[FP_SLOTS],argument_index[FP_SLOTS];
static uint32_t slot_calls[FP_SLOTS];
static uint64_t slot_max[FP_SLOTS];
static uint32_t site_return[FP_SITES];
static struct {uint32_t sp,address,slot,argument[8];uint64_t start;} stack[FP_DEPTH];
static unsigned depth;
static DWORD game_thread;
static uint32_t inverse_10us; /* 2^32 / ticks per 10 us, for integer-only scaling */
static uint64_t slow_ticks,stall_ticks,long_ticks,last_present,last_return;
static uint32_t last_slot,last_address;
static struct {uint32_t calls;uint64_t call,sleep,wait,present;Gap gap[FP_GAPS];} frame;
/* The current frame only: `frame` is the frame number plus one. Zero is before
 * the first frame, and those calls belong to no frame. */
static struct {uint32_t frame,calls,level,offset,argument;uint64_t sum,longest;} during[FP_SITES];
static uint16_t touched[FP_SITES];
static unsigned touched_count;
static uint32_t stack_low,stack_size; /* the game thread's own stack */
static struct {uint32_t base,size;} modules[MODULES];
/* One private record stack per other thread, found through a thread-local slot. */
typedef struct {uint32_t depth,low,size;struct {uint32_t sp,address,slot,argument;uint64_t start;} stack[FP_OTHER_DEPTH];} Other;
static Other others[FP_OTHER_THREADS];
static uint32_t others_used;
static uint32_t other_tls=TLS_OUT_OF_INDEXES;
static BYTE *pages,*page_cursor,*page_end;
static unsigned pages_used;
static struct {void **pointer;void *code;} pending[FP_SLOTS];
static unsigned pending_count;
static HANDLE reporter;

/* The timed path uses integer registers only. A called function may return a
 * value in x87 or SSE registers, and these helpers must not disturb it. */
#define TIMED __attribute__((target("general-regs-only"),used,cdecl,noinline))
static inline __attribute__((always_inline,target("general-regs-only"))) uint64_t ticks(void){
    uint32_t low,high;__asm__ volatile("rdtsc":"=a"(low),"=d"(high));return (uint64_t)high<<32|low;
}
static inline __attribute__((always_inline,target("general-regs-only"))) uint32_t tens(uint64_t t){
    uint32_t value=t>0xffffffffu?0xffffffffu:(uint32_t)t;
    return (uint32_t)(((uint64_t)value*inverse_10us)>>32);
}
extern void fp_enter(void) __asm__("fp_enter");
extern void fp_leave(void) __asm__("fp_leave");

static TIMED uint32_t where(uint32_t address){
    for(uint32_t i=1;i<MODULES;i++)
        if(modules[i].size&&address-modules[i].base<modules[i].size)return i<<28|(address-modules[i].base);
    return 0; /* Outside the FFXI modules: never publish the address itself. */
}
static TIMED Site *site(uint32_t slot,uint32_t address){
    uint32_t at=((address*2654435761u)^(slot*40503u))>>21;
    for(unsigned n=0;n<48;n++,at=(at+1)&(FP_SITES-1)){
        Site *s=&report.site[at];
        if(s->count&&s->slot==slot&&site_return[at]==address)return s;
        if(!s->count){
            if(report.sites>=FP_SITES-FP_SITES/8)break;
            report.sites++;site_return[at]=address;s->slot=slot;s->where=where(address);return s;
        }
    }
    report.lost_sites++;return NULL;
}
static TIMED void keep_gap(uint64_t now,uint32_t slot,uint32_t address){
    if(!last_return||!last_present)return;
    uint32_t us=tens(now-last_return)*10;unsigned smallest=0;
    for(unsigned i=1;i<FP_GAPS;i++)if(frame.gap[i].us<frame.gap[smallest].us)smallest=i;
    Gap *g=&frame.gap[smallest];if(us<=g->us)return;
    g->before_slot=last_slot;g->before_where=where(last_address);g->after_slot=slot;g->after_where=where(address);
    g->us=us;g->offset=tens(last_return-last_present)*10;
}
/* Books the finished frame per call site. Sums, not single calls, so that thirty
 * short sleeps show up like one long wait. */
static TIMED void close_sites(unsigned class,Stall *s){
    if(s)for(unsigned i=0;i<FP_CALLS;i++)s->call[i].us=0;
    for(unsigned t=0;t<touched_count;t++){
        uint32_t k=touched[t];Site *of=&report.site[k];
        if(class==FRAME_NORMAL)of->usual+=during[k].sum;
        if(class==FRAME_STALL){of->stalled+=during[k].sum;if(during[k].sum>=slow_ticks)of->stalls++;}
        if(!s)continue;
        uint32_t us=tens(during[k].sum)*10;unsigned at=FP_CALLS;
        while(at&&s->call[at-1].us<us)at--;
        if(at==FP_CALLS)continue;
        for(unsigned i=FP_CALLS-1;i>at;i--)s->call[i]=s->call[i-1];
        Call *c=&s->call[at];
        c->slot=of->slot;c->where=of->where;c->depth=during[k].level;c->us=us;
        c->longest=tens(during[k].longest)*10;c->offset=during[k].offset;c->calls=during[k].calls;c->argument=during[k].argument;
    }
    touched_count=0;
}
static TIMED void next_frame(uint64_t now){
    if(last_present){
        uint64_t whole=now-last_present,idle=frame.sleep+frame.present;
        uint64_t work=whole>idle?whole-idle:0;
        uint32_t a=tens(whole),b=tens(work),n=report.frames;
        unsigned class=whole>long_ticks?FRAME_LONG:whole>stall_ticks?FRAME_STALL:FRAME_NORMAL;
        report.frame_times[n%FP_FRAMES][0]=(uint16_t)(a>65535?65535:a);
        report.frame_times[n%FP_FRAMES][1]=(uint16_t)(b>65535?65535:b);
        report.frame_ms[a>=FP_HISTOGRAM*100?FP_HISTOGRAM-1:a/100]++;
        report.work_ms[b>=FP_HISTOGRAM*100?FP_HISTOGRAM-1:b/100]++;
        report.of[class].frames++;report.of[class].whole+=whole;report.of[class].call+=frame.call;
        report.of[class].sleep+=frame.sleep;report.of[class].wait+=frame.wait;report.of[class].present+=frame.present;
        Stall *s=NULL;
        if(class!=FRAME_NORMAL){
            s=&report.stall[report.stalls%FP_STALLS];
            s->frame=n;s->calls=frame.calls;s->start=last_present;s->us=a*10;
            s->call_us=tens(frame.call)*10;s->sleep_us=tens(frame.sleep)*10;s->present_us=tens(frame.present)*10;
            for(unsigned i=0;i<FP_GAPS;i++)s->gap[i]=frame.gap[i];
        }
        close_sites(class,s);if(s)report.stalls++;
        report.frames=n+1;
        /* A call made thousands of times a frame that never takes long cannot
         * be a stall. Stop timing it, so that measuring does not cost frames. */
        if(!(report.frames%64))for(uint32_t i=0;i<report.slots;i++){
            if(slot_calls[i]>64*1500&&slot_max[i]*10<slow_ticks&&!report.slot[i].muted){report.slot[i].muted=1;report.muted++;}
            slot_calls[i]=0;
        }
    }
    __builtin_memset(&frame,0,sizeof(frame));
    last_present=now;
}
typedef struct {uint32_t shape;uint16_t length;uint8_t drive,depth;char extension[4];} Shape;
static BOOL path_shape(Shape *out,uint32_t slot,uint32_t pointer);
static inline __attribute__((always_inline,target("general-regs-only"))) uint32_t this_thread(void){
    uint32_t id;__asm__("movl %%fs:0x24,%0":"=r"(id));return id;
}
/* The first 64 thread-local slots live in the thread block itself. */
static inline __attribute__((always_inline,target("general-regs-only"))) Other **other_slot(void){
    uint32_t block;__asm__("movl %%fs:0x18,%0":"=r"(block));return (Other**)(block+0xe10+other_tls*4);
}
static BOOL stack_bounds(uint32_t *low,uint32_t *size){
    /* The whole reservation: the committed part grows down as it is used. */
    uint32_t top;MEMORY_BASIC_INFORMATION region={0};__asm__("movl %%fs:4,%0":"=r"(top));
    if(!VirtualQuery(&region,&region,sizeof(region)))return FALSE;
    *low=(uint32_t)region.AllocationBase;*size=top-*low;return TRUE;
}
static TIMED void enter_other(uint32_t slot,uint32_t *returns){
    if(other_tls>=64)return;
    uint32_t sp=(uint32_t)returns,address=*returns;Other **own=other_slot(),*o=*own;
    if(!o){
        uint32_t n=__atomic_fetch_add(&others_used,1,__ATOMIC_SEQ_CST);if(n>=FP_OTHER_THREADS){others_used=FP_OTHER_THREADS;return;}
        o=&others[n];if(!stack_bounds(&o->low,&o->size))o->size=0;
        *own=o;
    }
    if(sp-o->low>=o->size||address==(uint32_t)fp_leave)return;
    while(o->depth&&o->stack[o->depth-1].sp<=sp)o->depth--;
    if(o->depth>=FP_OTHER_DEPTH)return;
    o->stack[o->depth].sp=sp;o->stack[o->depth].address=address;o->stack[o->depth].slot=slot;
    o->stack[o->depth].argument=returns[1+argument_index[slot]];
    *returns=(uint32_t)fp_leave;o->stack[o->depth].start=ticks();o->depth++;
}
static TIMED uint32_t leave_other(uint32_t sp){
    uint64_t now=ticks();Other *o=*other_slot();
    while(o->depth>1&&o->stack[o->depth-2].sp<sp)o->depth--;
    if(!o->depth||o->stack[o->depth-1].sp>=sp||sp-o->stack[o->depth-1].sp>132){
        uint32_t best=0,address=0; /* as in recover() below */
        for(unsigned i=0;i<FP_OTHER_DEPTH;i++)
            if(o->stack[i].address&&o->stack[i].sp<sp&&o->stack[i].sp>best){best=o->stack[i].sp;address=o->stack[i].address;}
        __atomic_fetch_add(&report.errors,1,__ATOMIC_RELAXED);return address;
    }
    unsigned level=--o->depth;uint32_t slot=o->stack[level].slot,address=o->stack[level].address;
    uint64_t spent=now-o->stack[level].start;
    if(spent>=slow_ticks){
        Shape shape={0,0,0,0,{0,0,0,0}};path_shape(&shape,slot,o->stack[level].argument);
        OtherCall *c=&report.other[__atomic_fetch_add(&report.others,1,__ATOMIC_RELAXED)%FP_OTHERS];
        c->slot=slot;c->where=where(address);c->thread=this_thread();c->us=tens(spent)*10;c->start=o->stack[level].start;c->level=level;
        c->shape=shape.shape;c->length=shape.length;c->drive=shape.drive;c->depth=shape.depth;__builtin_memcpy(c->extension,shape.extension,4);
    }
    return address;
}
TIMED void fp_enter_c(uint32_t slot,uint32_t *returns){
    if(this_thread()!=game_thread){enter_other(slot,returns);return;}
    uint32_t sp=(uint32_t)returns,address=*returns;
    if(report.slot[slot].muted||sp-stack_low>=stack_size)return;
    if(address==(uint32_t)fp_leave)return; /* A measured call that ends in a jump to another one. */
    uint64_t now=ticks();
    /* An exception or longjmp can skip returns. Those frames lie below us. */
    while(depth&&stack[depth-1].sp<=sp)depth--;
    if(depth>=FP_DEPTH){report.lost_depth++;return;}
    if(!depth)keep_gap(now,slot,address);
    if(report.slot[slot].kind==KIND_PRESENT)next_frame(now);
    stack[depth].sp=sp;stack[depth].address=address;stack[depth].slot=slot;
    for(unsigned i=0;i<8;i++)stack[depth].argument[i]=returns[i+1];
    frame.calls++;report.calls++;slot_calls[slot]++;
    *returns=(uint32_t)fp_leave;
    stack[depth].start=ticks();depth++;
}
static void object_ready(uint32_t slot,const uint32_t *argument,uint32_t *value);
/* Last resort: a record that was given up too early is still in the array. The
 * caller must get its own return address back whatever happened to our books. */
static TIMED uint32_t recover(uint32_t sp){
    uint32_t best=0,address=0;
    for(unsigned i=0;i<FP_DEPTH;i++)
        if(stack[i].address&&stack[i].sp<sp&&stack[i].sp>best){best=stack[i].sp;address=stack[i].address;}
    report.errors++;return address;
}
TIMED uint32_t fp_leave_c(uint32_t sp,uint32_t *value){
    if(this_thread()!=game_thread)return leave_other(sp);
    uint64_t now=ticks();
    while(depth>1&&stack[depth-2].sp<sp)depth--;
    if(!depth||stack[depth-1].sp>=sp||sp-stack[depth-1].sp>132)return recover(sp);
    unsigned level=--depth;
    uint32_t slot=stack[level].slot,address=stack[level].address;
    uint64_t spent=now-stack[level].start;
    Site *s=site(slot,address);
    if(s){
        s->count++;s->total+=spent;if(spent>s->max)s->max=spent;
        if(spent>=slow_ticks){
            if(s->slow&&now>s->last_slow){s->interval+=now-s->last_slow;s->intervals++;}
            s->slow++;s->last_slow=now;
        }
        if(level>s->level)s->level=level;
        if(last_present){
            uint32_t n=(uint32_t)(s-report.site),number=report.frames+1;
            if(during[n].frame!=number){
                during[n].frame=number;during[n].calls=0;during[n].sum=during[n].longest=0;during[n].level=level;
                touched[touched_count++]=(uint16_t)n; /* once per site and frame, so it cannot overflow */
            }
            during[n].calls++;during[n].sum+=spent;
            if(spent>=during[n].longest){
                during[n].longest=spent;during[n].offset=stack[level].start>last_present?tens(stack[level].start-last_present)*10:0;
                during[n].argument=report.slot[slot].path==0xff?stack[level].argument[argument_index[slot]]:0;
            }
        }
    }
    if(spent>slot_max[slot])slot_max[slot]=spent;
    if(!level){
        uint32_t kind=report.slot[slot].kind;
        frame.call+=spent;
        if(kind==KIND_SLEEP)frame.sleep+=spent;
        else if(kind==KIND_WAIT)frame.wait+=spent;
        else if(kind==KIND_PRESENT)frame.present+=spent;
    }
    /* Rare work only: a new object, or a slow call that names a file or key. */
    Shape shape;
    if(s&&spent>=slow_ticks&&path_shape(&shape,slot,stack[level].argument[argument_index[slot]])){
        s->shape=shape.shape;s->length=shape.length;s->drive=shape.drive;s->depth=shape.depth;__builtin_memcpy(s->extension,shape.extension,4);
    }
    if(after[slot]){uint32_t copy[8];for(unsigned i=0;i<8;i++)copy[i]=stack[level].argument[i];object_ready(slot,copy,value);}
    if(!level){last_slot=slot;last_address=address;last_return=ticks();}
    return address;
}
/* fp_enter: [esp] thunk, [esp+4] slot, [esp+8] the caller's return address.
 * fp_leave: reached by the measured function's own return instruction. */
__asm__(
".text\n.p2align 4\nfp_enter:\n"
"  pushl %eax\n  pushl %ecx\n  pushl %edx\n"
"  leal 20(%esp),%eax\n  pushl %eax\n  pushl 20(%esp)\n"
"  call _fp_enter_c\n  addl $8,%esp\n"
"  popl %edx\n  popl %ecx\n  popl %eax\n  ret $4\n"
".p2align 4\nfp_leave:\n"
"  subl $4,%esp\n  pushl %eax\n  pushl %edx\n  pushl %ecx\n"
"  leal 8(%esp),%eax\n  leal 16(%esp),%ecx\n  pushl %eax\n  pushl %ecx\n"
"  call _fp_leave_c\n  addl $8,%esp\n"
"  movl %eax,12(%esp)\n  popl %ecx\n  popl %edx\n  popl %eax\n  ret\n");

/* Thunks are written once, then made executable. Each batch starts on a fresh
 * page, so no page that has already run is ever written again. */
static BOOL page_open(void){
    if(!pages){pages=VirtualAlloc(NULL,FP_PAGES*4096,MEM_RESERVE,PAGE_NOACCESS);if(!pages)return FALSE;}
    if(pages_used>=FP_PAGES)return FALSE;
    page_cursor=VirtualAlloc(pages+pages_used*4096,4096,MEM_COMMIT,PAGE_READWRITE);
    if(!page_cursor)return FALSE;
    page_end=page_cursor+4096;pages_used++;return TRUE;
}
static BOOL redirect(void **pointer,void *value);
static void page_close(void){
    if(page_cursor){
        BYTE *start=page_end-4096;DWORD old;BOOL ready=VirtualProtect(start,4096,PAGE_EXECUTE_READ,&old);
        FlushInstructionCache(GetCurrentProcess(),start,4096);page_cursor=page_end=NULL;
        if(!ready){report.errors++;pending_count=0;return;}
    }
    /* Other threads may be calling these functions already. */
    for(unsigned i=0;i<pending_count;i++)redirect(pending[i].pointer,pending[i].code);
    pending_count=0;
}
static BOOL redirect_later(void **pointer,void *code){
    if(!code||pending_count>=FP_SLOTS)return FALSE;
    pending[pending_count].pointer=pointer;pending[pending_count++].code=code;return TRUE;
}
static void copy_name(char *out,size_t size,const char *in){
    size_t n=0;for(;in&&in[n]&&n+1<size;n++)out[n]=(in[n]>32&&in[n]<127&&in[n]!='"'&&in[n]!='\\')?in[n]:'?';
    memset(out+n,0,size-n);
}
static BOOL executable(const void *address){
    MEMORY_BASIC_INFORMATION region;
    return VirtualQuery(address,&region,sizeof(region))&&region.State==MEM_COMMIT&&
        (region.Protect&(PAGE_EXECUTE|PAGE_EXECUTE_READ|PAGE_EXECUTE_READWRITE|PAGE_EXECUTE_WRITECOPY));
}
static BOOL ours(const void *address){
    return pages&&(const BYTE*)address>=pages&&(const BYTE*)address<pages+FP_PAGES*4096;
}
/* Calls that never return normally, or are too small to matter. The clocks stay
 * in: thousands of reads in a frame give away a loop that only waits. */
static BOOL excluded(const char *name){
    static const char *const names[]={"ExitProcess","ExitThread","TerminateProcess","FreeLibraryAndExitThread","RaiseException","RtlUnwind",
        "UnhandledExceptionFilter","FatalAppExitA","GetLastError","SetLastError","TlsGetValue","TlsSetValue","TlsAlloc","TlsFree",
        "GetCurrentThreadId","GetCurrentProcessId","GetCurrentProcess","GetCurrentThread","QueryPerformanceFrequency","LeaveCriticalSection","IsProcessorFeaturePresent","EncodePointer","DecodePointer",
        "RtlCaptureContext","SwitchToFiber","ConvertThreadToFiber","CreateFiber","DeleteFiber","lstrlenA","lstrlenW","MulDiv","GetProcessHeap"};
    if(!strncmp(name,"Interlocked",11)||!strncmp(name,"RtlInterlocked",14)||strstr(name,"setjmp")||strstr(name,"longjmp")||name[0]=='_')return TRUE;
    for(unsigned i=0;i<sizeof(names)/sizeof(names[0]);i++)if(!strcmp(name,names[i]))return TRUE;
    return FALSE;
}
static const struct {const char *name;uint8_t kind,after,path,argument;} known[]={
    {"Sleep",KIND_SLEEP,0,0xff,0},{"SleepEx",KIND_SLEEP,0,0xff,0},
    {"WaitForSingleObject",KIND_WAIT,0,0xff,1},{"WaitForSingleObjectEx",KIND_WAIT,0,0xff,1},
    {"WaitForMultipleObjects",KIND_WAIT,0,0xff,3},{"WaitForMultipleObjectsEx",KIND_WAIT,0,0xff,3},
    {"MsgWaitForMultipleObjects",KIND_WAIT,0,0xff,3},{"MsgWaitForMultipleObjectsEx",KIND_WAIT,0,0xff,2},
    {"WSAWaitForMultipleEvents",KIND_WAIT,0,0xff,3},{"GetMessageA",KIND_WAIT,0,0,0},{"GetMessageW",KIND_WAIT,0,0,0},
    {"Direct3DCreate8",0,AFTER_D3D8,0,0},{"DirectInput8Create",0,AFTER_INPUT,0,0},{"DirectSoundCreate8",0,AFTER_SOUND,0,0},
    {"DirectSoundCreate",0,AFTER_SOUND,0,0},
    {"GetProcAddress",0,AFTER_PROCEDURE,0,0},
    {"CreateFileA",0,0,1,0},{"CreateFileW",0,0,2,0},{"FindFirstFileA",0,0,1,0},{"FindFirstFileW",0,0,2,0},
    {"GetFileAttributesA",0,0,1,0},{"GetFileAttributesW",0,0,2,0},{"GetFileAttributesExA",0,0,1,0},{"DeleteFileA",0,0,1,0},
    {"CreateDirectoryA",0,0,1,0},{"SetCurrentDirectoryA",0,0,1,0},{"GetFullPathNameA",0,0,1,0},{"GetLongPathNameA",0,0,1,0},
    {"GetShortPathNameA",0,0,1,0},{"GetDriveTypeA",0,0,1,0},{"GetDiskFreeSpaceA",0,0,1,0},{"GetDiskFreeSpaceExA",0,0,1,0},
    {"LoadLibraryA",0,0,1,0},{"LoadLibraryExA",0,0,1,0},{"LoadLibraryW",0,0,2,0},{"GetModuleHandleA",0,0,1,0},
    {"FindWindowA",0,0,1,0},{"gethostbyname",0,0,1,0},{"RegOpenKeyA",0,0,1,1},{"RegOpenKeyExA",0,0,1,1},{"RegOpenKeyExW",0,0,2,1},
    {"RegCreateKeyExA",0,0,1,1},{"RegQueryValueExA",0,0,1,1},{"RegQueryValueExW",0,0,2,1}
};
static int new_slot(unsigned module,const char *dll,const char *name,uint32_t ordinal,void *target){
    if(report.slots>=FP_SLOTS){report.errors++;return -1;}
    uint32_t n=report.slots;Slot *s=&report.slot[n];
    memset(s,0,sizeof(*s));s->module=(uint8_t)module;s->ordinal=ordinal;
    copy_name(s->dll,sizeof(s->dll),dll);if(name)copy_name(s->name,sizeof(s->name),name);
    targets[n]=target;after[n]=argument_index[n]=0;
    if(name)for(unsigned i=0;i<sizeof(known)/sizeof(known[0]);i++)if(!strcmp(name,known[i].name)){
        s->kind=known[i].kind;s->path=known[i].path;after[n]=known[i].after;argument_index[n]=known[i].argument;break;
    }
    /* Import libraries link DirectSoundCreate and DirectSoundCreate8 by ordinal. */
    if(!name&&(ordinal==1||ordinal==11)&&!_stricmp(dll,"dsound.dll"))after[n]=AFTER_SOUND;
    report.slots=n+1;return (int)n;
}
/* Not for other threads: waits, which idle workers sit in, and calls too small
 * and too frequent to be the reason that somebody waits for them. */
static BOOL main_thread_only(const Slot *s){
    static const char *const names[]={"EnterCriticalSection","TryEnterCriticalSection","InitializeCriticalSection","DeleteCriticalSection","HeapAlloc",
        "HeapFree","HeapReAlloc","HeapSize","GetTickCount","GetTickCount64","timeGetTime","QueryPerformanceCounter","GetMessageA","GetMessageW"};
    if(s->kind)return TRUE;
    for(unsigned i=0;i<sizeof(names)/sizeof(names[0]);i++)if(!strcmp(s->name,names[i]))return TRUE;
    return FALSE;
}
static void *thunk(uint32_t slot){
    if((!page_cursor||page_cursor+FP_THUNK>page_end)&&(page_close(),!page_open()))return NULL;
    BYTE *p=page_cursor;page_cursor+=FP_THUNK;memset(p,0xcc,FP_THUNK);
    static const BYTE compare[]={0x64,0x81,0x3d,0x24,0,0,0};  /* cmp dword ptr fs:[24h],game_thread */
    memcpy(p,compare,7);memcpy(p+7,&game_thread,4);
    p[11]=0x75;p[12]=10;                                      /* another thread: jump straight on */
    if(!main_thread_only(&report.slot[slot])){p[11]=p[12]=0x90;} /* or measure it as well */
    p[13]=0x68;memcpy(p+14,&slot,4);                          /* push slot */
    int32_t distance=(int32_t)((BYTE*)fp_enter-(p+23));p[18]=0xe8;memcpy(p+19,&distance,4);
    void **target=&targets[slot];p[23]=0xff;p[24]=0x25;memcpy(p+25,&target,4);
    return codes[slot]=p;
}
static BOOL redirect(void **pointer,void *value){
    DWORD old,unused,access=executable(pointer)?PAGE_EXECUTE_READWRITE:PAGE_READWRITE;
    if(!VirtualProtect(pointer,sizeof(*pointer),access,&old)){report.errors++;return FALSE;}
    InterlockedExchangePointer(pointer,value);
    if(!VirtualProtect(pointer,sizeof(*pointer),old,&unused))report.errors++;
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
static BOOL measure_import(void **target,const char *dll,const char *name,uint32_t ordinal,unsigned module){
    if((name&&excluded(name))||ours(*target)||!executable(*target))return FALSE; /* also skips imported data */
    int slot=new_slot(module,dll,name,ordinal,*target);
    return slot>=0&&redirect_later(target,thunk((uint32_t)slot));
}
static void method(void **table,unsigned index,const char *dll,const char *name,uint8_t kind,uint8_t ready){
    if(!table[index]||ours(table[index])||!executable(table[index]))return;
    int slot=new_slot(MODULE_MAIN,dll,name,0,table[index]);if(slot<0)return;
    report.slot[slot].kind=kind;after[slot]=ready;
    redirect_later(&table[index],thunk((uint32_t)slot));
}
#define METHOD(type,member,dll,kind,ready) method(table,offsetof(type,member)/sizeof(void*),dll,#member,kind,ready)
static void surface_table(void **table){METHOD(IDirect3DSurface8Vtbl,LockRect,"d3d8.surface",0,0);}
static void device_table(void **table){
    METHOD(IDirect3DDevice8Vtbl,Present,"d3d8.device",KIND_PRESENT,0);
    METHOD(IDirect3DDevice8Vtbl,TestCooperativeLevel,"d3d8.device",0,0);
    METHOD(IDirect3DDevice8Vtbl,GetAvailableTextureMem,"d3d8.device",0,0);
    METHOD(IDirect3DDevice8Vtbl,Reset,"d3d8.device",0,0);
    METHOD(IDirect3DDevice8Vtbl,GetBackBuffer,"d3d8.device",0,0);
    METHOD(IDirect3DDevice8Vtbl,GetRasterStatus,"d3d8.device",0,0);
    METHOD(IDirect3DDevice8Vtbl,CreateTexture,"d3d8.device",0,AFTER_TEXTURE);
    METHOD(IDirect3DDevice8Vtbl,CreateVertexBuffer,"d3d8.device",0,AFTER_VERTICES);
    METHOD(IDirect3DDevice8Vtbl,CreateIndexBuffer,"d3d8.device",0,AFTER_INDICES);
    METHOD(IDirect3DDevice8Vtbl,CreateRenderTarget,"d3d8.device",0,0);
    METHOD(IDirect3DDevice8Vtbl,CreateDepthStencilSurface,"d3d8.device",0,0);
    METHOD(IDirect3DDevice8Vtbl,CreateImageSurface,"d3d8.device",0,AFTER_SURFACE);
    METHOD(IDirect3DDevice8Vtbl,CopyRects,"d3d8.device",0,0);
    METHOD(IDirect3DDevice8Vtbl,UpdateTexture,"d3d8.device",0,0);
    METHOD(IDirect3DDevice8Vtbl,GetFrontBuffer,"d3d8.device",0,0);
    METHOD(IDirect3DDevice8Vtbl,SetRenderTarget,"d3d8.device",0,0);
    METHOD(IDirect3DDevice8Vtbl,BeginScene,"d3d8.device",0,0);
    METHOD(IDirect3DDevice8Vtbl,EndScene,"d3d8.device",0,0);
    METHOD(IDirect3DDevice8Vtbl,Clear,"d3d8.device",0,0);
    METHOD(IDirect3DDevice8Vtbl,DrawPrimitive,"d3d8.device",0,0);
    METHOD(IDirect3DDevice8Vtbl,DrawIndexedPrimitive,"d3d8.device",0,0);
    METHOD(IDirect3DDevice8Vtbl,DrawPrimitiveUP,"d3d8.device",0,0);
    METHOD(IDirect3DDevice8Vtbl,DrawIndexedPrimitiveUP,"d3d8.device",0,0);
    METHOD(IDirect3DDevice8Vtbl,CreateVertexShader,"d3d8.device",0,0);
    METHOD(IDirect3DDevice8Vtbl,CreatePixelShader,"d3d8.device",0,0);
}
static void input_device_table(void **table){
    METHOD(IDirectInputDevice8AVtbl,GetCapabilities,"dinput8.device",0,0);
    METHOD(IDirectInputDevice8AVtbl,EnumObjects,"dinput8.device",0,0);
    METHOD(IDirectInputDevice8AVtbl,SetProperty,"dinput8.device",0,0);
    METHOD(IDirectInputDevice8AVtbl,Acquire,"dinput8.device",0,0);
    METHOD(IDirectInputDevice8AVtbl,Unacquire,"dinput8.device",0,0);
    METHOD(IDirectInputDevice8AVtbl,GetDeviceState,"dinput8.device",0,0);
    METHOD(IDirectInputDevice8AVtbl,GetDeviceData,"dinput8.device",0,0);
    METHOD(IDirectInputDevice8AVtbl,SetDataFormat,"dinput8.device",0,0);
    METHOD(IDirectInputDevice8AVtbl,SetCooperativeLevel,"dinput8.device",0,0);
    METHOD(IDirectInputDevice8AVtbl,CreateEffect,"dinput8.device",0,0);
    METHOD(IDirectInputDevice8AVtbl,SendForceFeedbackCommand,"dinput8.device",0,0);
    METHOD(IDirectInputDevice8AVtbl,Poll,"dinput8.device",0,0);
}
static void sound_buffer_table(void **table){
    METHOD(IDirectSoundBuffer8Vtbl,Release,"dsound.buffer",0,0);
    METHOD(IDirectSoundBuffer8Vtbl,GetCurrentPosition,"dsound.buffer",0,0);
    METHOD(IDirectSoundBuffer8Vtbl,GetStatus,"dsound.buffer",0,0);
    METHOD(IDirectSoundBuffer8Vtbl,Lock,"dsound.buffer",0,0);
    METHOD(IDirectSoundBuffer8Vtbl,Unlock,"dsound.buffer",0,0);
    METHOD(IDirectSoundBuffer8Vtbl,Play,"dsound.buffer",0,0);
    METHOD(IDirectSoundBuffer8Vtbl,Stop,"dsound.buffer",0,0);
    METHOD(IDirectSoundBuffer8Vtbl,SetVolume,"dsound.buffer",0,0);
}
/* Runs on the game thread after a successful create call; argument[0] is the
 * object for a method, or the first parameter for a plain function. */
static void object_ready(uint32_t slot,const uint32_t *argument,uint32_t *value){
    DWORD saved=GetLastError();unsigned at=0;void **table=NULL;
    switch(after[slot]){
        case AFTER_D3D8:
            if(*value){table=*(void***)*value;METHOD(IDirect3D8Vtbl,CreateDevice,"d3d8",0,AFTER_DEVICE);}
            break;
        case AFTER_PROCEDURE:
            /* Functions looked up by name, such as the XInput wrapper's. */
            if(*value&&argument[1]>0xffff&&!excluded((const char*)argument[1])&&!ours((void*)*value)&&executable((void*)*value)){
                void *code=NULL;
                for(uint32_t n=0;n<report.slots&&!code;n++)
                    if(targets[n]==(void*)*value&&!strcmp(report.slot[n].dll,"GetProcAddress"))code=codes[n];
                if(!code){int n=new_slot(MODULE_MAIN,"GetProcAddress",(const char*)argument[1],0,(void*)*value);if(n>=0)code=thunk((uint32_t)n);}
                if(code)*value=(uint32_t)code;
            }
            break;
        case AFTER_DEVICE:case AFTER_SURFACE:case AFTER_INPUT_DEVICE:case AFTER_SOUND_BUFFER:
        case AFTER_TEXTURE:case AFTER_VERTICES:case AFTER_INDICES:case AFTER_INPUT:case AFTER_SOUND:
            at=after[slot]==AFTER_DEVICE?6:after[slot]==AFTER_TEXTURE?7:after[slot]==AFTER_SURFACE?4:
               after[slot]==AFTER_INPUT?3:after[slot]==AFTER_SOUND?1:
               after[slot]==AFTER_INPUT_DEVICE||after[slot]==AFTER_SOUND_BUFFER?2:5;
            if((int32_t)*value<0||!argument[at]||!*(void***)argument[at])break;
            table=**(void****)argument[at];
            switch(after[slot]){
                case AFTER_DEVICE:device_table(table);report.state|=STATE_DEVICE_HOOKED;break;
                case AFTER_SURFACE:surface_table(table);break;
                case AFTER_TEXTURE:METHOD(IDirect3DTexture8Vtbl,LockRect,"d3d8.texture",0,0);break;
                case AFTER_VERTICES:METHOD(IDirect3DVertexBuffer8Vtbl,Lock,"d3d8.vertices",0,0);break;
                case AFTER_INDICES:METHOD(IDirect3DIndexBuffer8Vtbl,Lock,"d3d8.indices",0,0);break;
                case AFTER_INPUT:
                    METHOD(IDirectInput8AVtbl,CreateDevice,"dinput8",0,AFTER_INPUT_DEVICE);
                    METHOD(IDirectInput8AVtbl,EnumDevices,"dinput8",0,0);
                    METHOD(IDirectInput8AVtbl,GetDeviceStatus,"dinput8",0,0);report.state|=STATE_INPUT_HOOKED;break;
                case AFTER_INPUT_DEVICE:input_device_table(table);break;
                case AFTER_SOUND:
                    METHOD(IDirectSound8Vtbl,CreateSoundBuffer,"dsound",0,AFTER_SOUND_BUFFER);
                    METHOD(IDirectSound8Vtbl,DuplicateSoundBuffer,"dsound",0,AFTER_SOUND_BUFFER);report.state|=STATE_SOUND_HOOKED;break;
                case AFTER_SOUND_BUFFER:sound_buffer_table(table);break;
            }
            break;
    }
    page_close();SetLastError(saved);
}
static BOOL path_shape(Shape *s,uint32_t slot,uint32_t pointer){
    unsigned kind=report.slot[slot].path;
    if((kind!=1&&kind!=2)||pointer<=0xffff)return FALSE;
    DWORD saved=GetLastError();WCHAR text[260];BYTE raw[520];SIZE_T got=0;unsigned n=0,dot=0;
    BOOL wide=kind==2;
    /* Bounded copy that cannot fault: the buffer may end at a page boundary. */
    SIZE_T room=4096-(pointer&4095);if(room>sizeof(raw))room=sizeof(raw);
    BOOL read=ReadProcessMemory(GetCurrentProcess(),(void*)pointer,raw,room,&got);
    SetLastError(saved);if(!read)return FALSE;
    for(;n<259&&(n+1)*(wide?2u:1u)<=got;n++){text[n]=wide?(WCHAR)(raw[n*2]|raw[n*2+1]<<8):raw[n];if(!text[n])break;}
    uint32_t hash=2166136261u,folders=0;
    for(unsigned i=0;i<n;i++){
        WCHAR c=text[i];if(c>='A'&&c<='Z')c+=32;if(c=='/')c='\\';
        hash=(hash^(c&255))*16777619u;if(c=='\\'){folders++;dot=0;}if(c=='.')dot=i+1;
    }
    s->shape=hash;s->length=(uint16_t)n;s->depth=(uint8_t)(folders>255?255:folders);
    s->drive=n>1&&text[1]==':'&&((text[0]|32)>='a'&&(text[0]|32)<='z')?(uint8_t)(text[0]|32):0;
    memset(s->extension,0,4);
    for(unsigned i=0;dot&&i<4&&dot+i<n;i++){
        WCHAR c=text[dot+i];if(c>='A'&&c<='Z')c+=32;
        s->extension[i]=(c>='a'&&c<='z')||(c>='0'&&c<='9')?(char)c:'?';
    }
    return TRUE;
}

static uint64_t counter(void){LARGE_INTEGER value;QueryPerformanceCounter(&value);return (uint64_t)value.QuadPart;}
static void publish(void){
    if(!shared)return;
    report.tsc_now=ticks();report.qpc_now=counter();
    /* An odd sequence marks a copy in progress for the reader. */
    uint32_t next=(report.sequence+2)&~1u;
    shared->sequence=next-1;MemoryBarrier();
    memcpy((BYTE*)shared+offsetof(Report,process),(BYTE*)&report+offsetof(Report,process),sizeof(report)-offsetof(Report,process));
    shared->magic=FP_MAGIC;shared->version=FP_VERSION;shared->size=sizeof(report);
    MemoryBarrier();shared->sequence=report.sequence=next;
}
static DWORD WINAPI publish_loop(void *unused){(void)unused;for(;;){Sleep(2000);publish();}return 0;}
static BOOL calibrate(void){
    if(counter()-report.qpc_start<report.qpc_frequency/10)Sleep(110);
    uint64_t elapsed=counter()-report.qpc_start,spent=ticks()-report.tsc_start;
    while((elapsed|spent)>>38){elapsed>>=1;spent>>=1;} /* a long login must not overflow the product below */
    if(!elapsed||!spent||!report.qpc_frequency||report.qpc_frequency>>26)return FALSE;
    report.ticks_per_second=spent*report.qpc_frequency/elapsed;
    if(report.ticks_per_second<1000000u||report.ticks_per_second>100000000000ull)return FALSE;
    slow_ticks=report.ticks_per_second*FP_SLOW_MS/1000;stall_ticks=report.ticks_per_second*FP_STALL_MS/1000;
    long_ticks=report.ticks_per_second*FP_LONG_MS/1000;
    inverse_10us=(uint32_t)((100000ull<<32)/report.ticks_per_second);
    return inverse_10us!=0;
}
static void remember(unsigned id,HMODULE module){
    IMAGE_NT_HEADERS32 *nt=headers(module);if(!nt)return;
    modules[id].base=(uint32_t)module;modules[id].size=nt->OptionalHeader.SizeOfImage;
}
static void begin(HMODULE main,HMODULE core){
    if(game_thread||!shared)return;
    if(!calibrate()){report.errors++;publish();return;}
    if(!stack_bounds(&stack_low,&stack_size)){report.errors++;publish();return;}
    other_tls=TlsAlloc();
    report.thread=game_thread=GetCurrentThreadId();report.stall_ms=FP_STALL_MS;report.long_ms=FP_LONG_MS;
    remember(MODULE_MAIN,main);remember(MODULE_CORE,core);
    if(imports(main,MODULE_MAIN,measure_import))report.state|=STATE_MAIN_HOOKED;
    if(imports(core,MODULE_CORE,measure_import))report.state|=STATE_CORE_HOOKED;
    page_close();publish();
    reporter=CreateThread(NULL,65536,publish_loop,NULL,0,NULL);
    if(reporter)SetThreadPriority(reporter,THREAD_PRIORITY_LOWEST);else report.errors++;
}

/* Reach the game the way windows/startup-trace.c does: the loader creates the
 * FFXI entry class, and that module creates the main class. */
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
        if(IsEqualGUID(cls,&entry_class)){
            HMODULE ffxi=GetModuleHandleW(L"FFXi.dll");remember(MODULE_FFXI,ffxi);imports(ffxi,MODULE_FFXI,observe_ffxi);
        }else if(IsEqualGUID(cls,&main_class)){
            HMODULE core=GetModuleHandleW(L"polcore.dll");
            begin(GetModuleHandleW(L"FFXiMain.dll"),core?core:GetModuleHandleW(L"polcoreeu.dll"));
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
static void open_report(void){
    WCHAR path[MAX_PATH];DWORD n=GetEnvironmentVariableW(L"LSB_FRAME_PROFILE",path,MAX_PATH);
    if(!n||n>=MAX_PATH)return;
    /* The supervisor creates the file at its full size; never create or grow one. */
    HANDLE file=CreateFileW(path,GENERIC_READ|GENERIC_WRITE,FILE_SHARE_READ|FILE_SHARE_WRITE,NULL,OPEN_EXISTING,0,NULL);
    if(file==INVALID_HANDLE_VALUE)return;
    LARGE_INTEGER size;HANDLE map=NULL;
    if(GetFileSizeEx(file,&size)&&size.QuadPart==(LONGLONG)sizeof(Report))map=CreateFileMappingW(file,NULL,PAGE_READWRITE,0,0,NULL);
    if(map){shared=MapViewOfFile(map,FILE_MAP_ALL_ACCESS,0,0,sizeof(Report));CloseHandle(map);}
    CloseHandle(file);
}
__declspec(dllexport) void WINAPI LsbFrameProfile(void){}
/* App-owned fixture entry; a real launch attaches through the COM classes. */
__declspec(dllexport) void WINAPI LsbFrameProfileModules(HMODULE main,HMODULE core){begin(main,core);}
__declspec(dllexport) void WINAPI LsbFrameProfilePublish(void){publish();}
BOOL WINAPI DllMain(HINSTANCE dll,DWORD reason,LPVOID reserved){
    (void)reserved;
    if(reason==DLL_PROCESS_ATTACH){
        DisableThreadLibraryCalls(dll);open_report();
        if(!shared)return TRUE; /* Nothing to report to: leave the process alone. */
        LARGE_INTEGER frequency;QueryPerformanceFrequency(&frequency);
        report.qpc_frequency=(uint64_t)frequency.QuadPart;report.process=GetCurrentProcessId();report.state=STATE_LOADED;
        report.tsc_start=ticks();report.qpc_start=counter();
        imports(GetModuleHandleW(NULL),MODULE_OTHER,observe_loader);publish();
    }
    if(reason==DLL_PROCESS_DETACH&&shared){report.state|=STATE_FINISHED;publish();}
    return TRUE;
}
