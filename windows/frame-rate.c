/* Opt-in frame rate control for one launch: an even 30, 60, or 60 that falls back to 30.
 *
 * The client moves its world by whole sixtieths of a second per drawn frame. Its
 * pacer averages the last four frames, cuts off the fraction and stores the
 * result. A frame that takes longer than its target therefore slows the whole
 * world down. This DLL finishes the pacer's work once per frame: it waits to an
 * even pace, measures the real time since the last frame, and hands the world
 * the whole sixtieths that have passed. The rest is carried to the next frame,
 * so the world keeps its real speed at any frame rate.
 *
 * One call replaces one six-byte instruction of the pacer, in memory only, and
 * only after the pacer and its object were recognised. If anything does not
 * match, nothing is changed and the client keeps its own 30 FPS. A launch with
 * the client's own pacing never loads this DLL.
 *
 * The client also waits for its worker threads with Sleep(1), which costs a
 * whole millisecond even when the worker is done at once. Those waits start
 * short here and grow to the original length. Other things that it asks Windows
 * for again and again are in game-chores.h. How it stops waiting for the graphics
 * chip is in visibility.h.
 *
 * What leaves the process: numbers, and the place in a module if the game stops by
 * itself (crash-note.h). Never addresses, input or text.
 * The client's timing is described in docs/frame-rate-0.10.0.md with its source.
 * runtime/frame_rate.py reads the result; keep both layouts in step. */
#include "game-modules.h"
#include "crash-note.h"
#include <stddef.h>

#define FR_MAGIC 0x31525346u /* "FSR1" */
#define FR_VERSION 2u
#define FR_WINDOWS 3600u     /* about one second each */
#define FR_EVENTS 64u
#define FR_BUCKETS 64u
#define FR_LOADING_MS 250u   /* longer frames are loading, not play */
#define FR_STEPS 20u         /* the client's own limit for one frame */
#define FR_FRAME_NS 16666667u
#define FR_TRIES 300u
/* A recording compares: in each half minute, the game goes without the one speed-up for some
 * seconds, and later without the other. The seconds before and after show what it brings at
 * the same place. */
#define FR_COMPARE_S 30u
#define FR_COMPARE_FROM 9u
#define FR_COMPARE_LONG 6u

/* The client's frame object, relative to the pointer the pacer works with. */
#define AT_STEP 0x28u        /* float: sixtieths that this frame moves the world by */
#define AT_STEP_LIMITED 0x2cu
#define AT_DIVISOR 0x30u     /* 2 is 30 FPS, 1 is 60, 0 does not wait */

enum {MODE_30,MODE_60,MODE_AUTO,MODES};
enum {STATE_LOADED=1,STATE_ATTACHED=2,STATE_WORLD_KNOWN=4,STATE_SHORT_WAITS=8,STATE_PACING=16,STATE_FINISHED=32};
enum {OK,NO_MODULE,NO_PACER,NO_CONSTANT,NO_DIVISOR,NO_ACCESS,NO_OBJECT,NO_CLOCK};
enum {HOLD_NONE,HOLD_CHOSEN,HOLD_LOBBY,HOLD_SLOW,HOLD_HEAT}; /* why the target is 30 */
enum {AT_30,AT_60,TARGETS};
enum {OPTION_VISIBILITY=1,OPTION_COMPARE_VISIBILITY=2,OPTION_COMPARE_CORE=4}; /* what the launcher asks for */
enum {PART_ALL,PART_NO_VISIBILITY,PART_NO_CORE}; /* the speed-up that the game goes without right now */

typedef struct {uint16_t span_ms,work,longest;uint8_t frames,late,target,hold,steps,loading;} Window; /* times in 10 us; loading holds the part as well, from bit 1 on */
typedef struct {uint32_t window;uint8_t target,hold;uint16_t fps10,work,unused;} Event;
/* What game-chores.h saved: questions that went to Windows, and those that did not have to. */
typedef struct {
    uint32_t state,net_asked,net_kept,net_slowest_us,net_refreshed;
    uint32_t metric_asked,metric_kept,metric_slowest_us,input_asked,input_kept;
    uint32_t locks,lock_kernel,lock_quick,lock_shared,unused[2];
} Chores;
/* What visibility.h did: checks that got an earlier picture, those that had none yet, and those
 * that went the client's own way, with the time that this took. */
typedef struct {
    uint32_t state,checks,answered,first,held,exact,exact_us,nobody;
    uint32_t twice,characters,answer_us,slowest_us,slow,lost,unused[2];
} Sight;
typedef struct {
    uint32_t magic,version,size,sequence;
    /* Written by the launcher, read once per frame. */
    uint32_t mode,heat,frame_ns;int32_t steer_ns;
    /* Written by the game. */
    uint32_t process,thread,state,unavailable;
    uint32_t target,hold,world,first_divisor;
    uint32_t windows,events,loads,repaired; /* repaired: frames whose step the client would have got wrong */
    uint32_t late[TARGETS],short_waits,full_waits;
    uint32_t margin_ns,oversleep_ns,failures,part;
    uint64_t ticks_per_second,played,moved;  /* ticks in play, and the world's ticks in the same time */
    uint64_t frames_at[TARGETS],time_at[TARGETS],work_at[TARGETS];
    uint32_t work_half_ms[TARGETS][FR_BUCKETS],frame_ms[TARGETS][FR_BUCKETS];
    Window window[FR_WINDOWS];
    Event event[FR_EVENTS];
    Chores chores;
    Sight sight;
    CrashNote crash; /* written by crash-note.h alone, straight into the shared copy */
    uint32_t options,reserved[3]; /* written by the launcher, read once per frame */
} Report;
_Static_assert(sizeof(Window)==12&&sizeof(Event)==12,"layout");
_Static_assert(offsetof(Report,mode)==16&&offsetof(Report,process)==32&&offsetof(Report,ticks_per_second)==112,"layout");
_Static_assert(offsetof(Report,work_half_ms)==184&&offsetof(Report,window)==1208&&offsetof(Report,event)==44408&&offsetof(Report,chores)==45176&&offsetof(Report,sight)==45240&&offsetof(Report,crash)==45304&&offsetof(Report,options)==45544&&sizeof(Report)==45560,"layout");
_Static_assert(offsetof(Report,part)==108&&sizeof(Sight)==64,"layout");

static Report report;
static Report *shared;
static DWORD game_thread;
static uint8_t *volatile *frame_object;      /* the client's own pointer to its frame object */
static const volatile uint32_t *character;   /* zero in the lobby, set in the world */
static BOOL pacing;static unsigned tries;
static uint64_t second;                      /* clock ticks in one second */
static uint64_t started,next_q8,published;   /* the current frame, the next deadline in 1/256 ticks */
static int64_t balance_q8;                   /* world time not yet handed out */
static uint64_t margin;                      /* the last part of a wait is not slept */
static struct {uint64_t start,work,longest;uint32_t frames,late,steps,loading,part;} current;
static struct {BOOL fast;uint32_t slow,good,wait,pause,settle,hold;} judge={TRUE,0,0,0,0,3,HOLD_NONE};

/* The frame path uses integer registers only, so that the caller's floating point
 * stack needs no saving. FEX 2510 gives it back in another order after FXRSTOR. */
#define INTEGER __attribute__((target("general-regs-only")))
NTSYSAPI NTSTATUS NTAPI NtDelayExecution(BOOLEAN,const LARGE_INTEGER*);
/* A pointer, so that the frame profile can book this wait as waiting. */
__declspec(dllexport) NTSTATUS (NTAPI *LsbFrameRateWait)(BOOLEAN,const LARGE_INTEGER*)=NtDelayExecution;
/* 1 while the target is 60. A shorter frame is a stall for the profile then. */
__declspec(dllexport) volatile uint32_t LsbFrameRateFast;
/* Not zero while a speed-up is left out to compare. Those frames say nothing about stalls. */
__declspec(dllexport) volatile uint32_t LsbFrameRatePart;
static INTEGER uint64_t clock_now(void){LARGE_INTEGER value;QueryPerformanceCounter(&value);return (uint64_t)value.QuadPart;}
static INTEGER uint64_t from_us(uint32_t us){return second*us/1000000u;}
static INTEGER uint32_t to_ns(uint64_t ticks){uint64_t ns=ticks*1000000000ull/second;return ns>0xffffffffu?0xffffffffu:(uint32_t)ns;}
static INTEGER uint16_t to_10us(uint64_t ticks){uint64_t value=ticks*100000u/second;return value>65535?65535:(uint16_t)value;}
static INTEGER void sleep_ticks(uint64_t ticks){
    LARGE_INTEGER time;time.QuadPart=-(LONGLONG)(ticks*10000000u/second);if(time.QuadPart)LsbFrameRateWait(FALSE,&time);
}

static void game_failed(void){report.failures++;}
#include "game-chores.h"
#include "visibility.h"

static INTEGER void copy_words(uint32_t *to,const uint32_t *from,size_t count){
    __asm__ volatile("rep movsl":"+D"(to),"+S"(from),"+c"(count)::"memory");
}
static INTEGER void publish(uint64_t now){
    if(!shared)return;
    published=now;
    /* An odd sequence marks a copy in progress for the reader. The launcher's
     * own fields before `process` are never written here. */
    uint32_t next=(report.sequence+2)&~1u;
    shared->sequence=next-1;__sync_synchronize();
    copy_words((uint32_t*)(void*)((BYTE*)shared+offsetof(Report,process)),&report.process,(offsetof(Report,crash)-offsetof(Report,process))/4);
    shared->magic=FR_MAGIC;shared->version=FR_VERSION;shared->size=sizeof(report);
    __sync_synchronize();shared->sequence=report.sequence=next;
}

/* A plain sleep wakes up a little late, by an amount that depends on the
 * system. Sleep until shortly before the deadline and look at the clock for the
 * rest; the margin follows what the last waits needed. */
static INTEGER uint64_t wait_until(uint64_t deadline){
    uint64_t now=clock_now();
    while(now<deadline){
        uint64_t left=deadline-now;
        if(left<=margin){YieldProcessor();now=clock_now();continue;}
        uint64_t planned=deadline-margin;
        sleep_ticks(left-margin);now=clock_now();
        if(now>planned){
            uint64_t over=now-planned,wanted=over+over/4+from_us(30);
            margin=wanted>margin?wanted:margin-(margin-wanted)/64;
            uint64_t low=from_us(80),high=from_us(1500);
            margin=margin<low?low:margin>high?high:margin;
            report.oversleep_ns=to_ns(over);report.margin_ns=to_ns(margin);
        }
    }
    return now;
}

/* One frame at 60 FPS in 1/256 ticks: what the display really does, if that is known. */
static INTEGER uint64_t frame_q8(void){
    uint32_t ns=shared->frame_ns;
    if(ns<FR_FRAME_NS-100000u||ns>FR_FRAME_NS+100000u)ns=FR_FRAME_NS;
    return (uint64_t)ns*second/1000000u*256u/1000u;
}
static INTEGER uint64_t pace(uint64_t now,uint64_t period_q8){
    uint64_t now_q8=now<<8;int32_t steer=shared->steer_ns;
    if(steer>-83000&&steer<83000)period_q8+=(uint64_t)((int64_t)steer*(int64_t)second*256/1000000000);
    /* A whole frame late: leave the missed ones out and stay on the same beat, which
     * may be the display's. Never catch up in a burst. */
    if(!next_q8)next_q8=now_q8;
    else if(now_q8>=next_q8+period_q8)next_q8+=(now_q8-next_q8)/period_q8*period_q8;
    else if(now_q8<next_q8)now=wait_until((next_q8+255)>>8);
    next_q8+=period_q8;
    return now;
}

static INTEGER void note(uint32_t target,uint32_t hold,uint32_t fps10,uint16_t work){
    Event *e=&report.event[report.events++%FR_EVENTS];
    e->window=report.windows;e->target=(uint8_t)(target==AT_60?60:30);e->hold=(uint8_t)hold;
    e->fps10=(uint16_t)fps10;e->work=work;e->unused=0;
}
/* Automatic mode, once per window: 30 when 60 is out of reach, and back when a
 * frame's work fits again. Each failed try waits twice as long for the next. */
static INTEGER void decide(uint32_t mode,uint32_t heat,uint32_t fps10,uint16_t work,BOOL steady){
    BOOL before=judge.fast;
    if(mode!=MODE_AUTO){judge.fast=TRUE;judge.slow=judge.good=judge.wait=judge.pause=0;judge.settle=3;judge.hold=HOLD_NONE;return;}
    if(heat){
        judge.fast=FALSE;judge.hold=HOLD_HEAT;judge.wait=10;judge.slow=judge.good=0;
    }else if(!steady){judge.slow=0;judge.settle=3;return;} /* loading and a new scene say nothing yet */
    else if(judge.settle){judge.settle--;return;}
    else if(judge.fast){
        if(fps10<500){
            judge.good=0;
            if(++judge.slow>=3){
                judge.fast=FALSE;judge.hold=HOLD_SLOW;judge.slow=0;
                judge.pause=judge.pause?judge.pause>=60?120:judge.pause*2:10;judge.wait=judge.pause;
            }
        }else{judge.slow=0;if(++judge.good>=60)judge.pause=0;}
    }else if(judge.wait)judge.wait--;
    else if(work<=2000){judge.fast=TRUE;judge.hold=HOLD_NONE;judge.slow=judge.good=0;judge.settle=1;} /* 20 ms at 30 FPS, where the cores run slower */
    if(before!=judge.fast)note(judge.fast?AT_60:AT_30,judge.hold,fps10,work);
}
static INTEGER void close_window(uint64_t now,uint32_t mode,BOOL world,BOOL early){
    uint64_t span=now-current.start;
    if((span<second&&!early)||!span)return;
    uint32_t fps10=(uint32_t)(current.frames*10ull*second/span);
    uint16_t work=to_10us(current.frames?current.work/current.frames:0);
    Window *w=&report.window[report.windows++%FR_WINDOWS];uint64_t ms=span*1000/second;
    w->span_ms=ms>65535?65535:(uint16_t)ms;w->work=work;w->longest=to_10us(current.longest);
    w->frames=current.frames>255?255:(uint8_t)current.frames;w->late=current.late>255?255:(uint8_t)current.late;
    w->target=(uint8_t)(report.target==AT_60?60:30);w->hold=(uint8_t)report.hold;
    w->steps=current.steps>255?255:(uint8_t)current.steps;w->loading=(uint8_t)((current.loading!=0)|current.part<<1);
    decide(mode,shared->heat,fps10,work,world&&!current.loading&&!early&&!current.part);
    memset(&current,0,sizeof(current));current.start=now;current.part=report.part;
}

/* Which speed-up to leave out now, if the launcher asked for a comparison. */
static INTEGER uint32_t part_of(uint64_t now,uint32_t options,BOOL world){
    static uint64_t begun;
    if(!world||!(options&(OPTION_COMPARE_VISIBILITY|OPTION_COMPARE_CORE))){begun=0;return PART_ALL;}
    if(!begun)begun=now;
    uint32_t at=(uint32_t)((now-begun)/second%FR_COMPARE_S),half=at/(FR_COMPARE_S/2),in=at%(FR_COMPARE_S/2);
    if(in<FR_COMPARE_FROM||in>=FR_COMPARE_FROM+FR_COMPARE_LONG)return PART_ALL;
    return half?options&OPTION_COMPARE_CORE?PART_NO_CORE:PART_ALL:options&OPTION_COMPARE_VISIBILITY?PART_NO_VISIBILITY:PART_ALL;
}

/* The float values of 1 to 20, so that no floating point is needed. */
static const float whole[FR_STEPS+1]={0,1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,16,17,18,19,20};
static INTEGER uint32_t steps_of(uint32_t bits){
    const uint32_t *table=(const uint32_t*)(const void*)whole;
    for(uint32_t n=1;n<=FR_STEPS;n++)if(table[n]==bits)return n;
    return 0;
}
/* The first frames: is this the object that the frame rate belongs to? */
static INTEGER BOOL recognised(uint8_t *object){
    uint32_t divisor=*(uint32_t*)(object+AT_DIVISOR);
    return object==*frame_object&&divisor>=1&&divisor<=2&&steps_of(*(uint32_t*)(object+AT_STEP_LIMITED));
}
static __attribute__((used,cdecl,noinline)) INTEGER void fr_frame(uint8_t *object) __asm__("fr_frame");
static INTEGER void fr_frame(uint8_t *object){
    if(!shared||report.unavailable)return;
    uint64_t arrived=clock_now();BOOL first=!pacing;
    if(first){
        if(!recognised(object)){if(++tries>=FR_TRIES){report.unavailable=NO_OBJECT;publish(arrived);}return;}
        pacing=TRUE;game_thread=GetCurrentThreadId();report.thread=game_thread;report.state|=STATE_PACING;
        report.first_divisor=*(uint32_t*)(object+AT_DIVISOR);started=current.start=arrived;
    }else if(object!=*frame_object){ /* never seen; give the client its own pace back */
        if(*(uint32_t*)(object+AT_DIVISOR)==0)*(uint32_t*)(object+AT_DIVISOR)=2;
        LsbFrameRateFast=0;report.unavailable=NO_OBJECT;publish(arrived);return;
    }
    uint32_t mode=shared->mode;if(mode>=MODES)mode=MODE_30;
    BOOL world=!character||*character!=0;
    uint32_t target=AT_60,hold=HOLD_NONE;
    if(!world){target=AT_30;hold=HOLD_LOBBY;} /* the lobby counts frames that were made for 30 */
    else if(mode==MODE_30){target=AT_30;hold=HOLD_CHOSEN;}
    else if(mode==MODE_AUTO&&!judge.fast){target=AT_30;hold=judge.hold;}
    LsbFrameRateFast=target==AT_60;

    uint64_t unit=frame_q8(),now=pace(arrived,target==AT_60?unit:unit*2);
    uint64_t work=arrived-started,elapsed=now-started;started=now;
    /* The world's share of this frame, to the nearest whole sixtieth. */
    uint32_t steps;balance_q8+=(int64_t)(elapsed<<8);
    if(elapsed<<8>=unit*FR_STEPS){steps=FR_STEPS;balance_q8=0;}
    else{
        int64_t half=balance_q8+(int64_t)(unit/2);
        steps=half<(int64_t)unit?1:(uint32_t)((uint64_t)half/unit);if(steps>FR_STEPS)steps=FR_STEPS;
        balance_q8-=(int64_t)(steps*unit);
        if(balance_q8<-(int64_t)unit)balance_q8=-(int64_t)unit;
    }
    if(steps_of(*(uint32_t*)(object+AT_STEP_LIMITED))!=steps)report.repaired++;
    memcpy(object+AT_STEP,&whole[steps],4);memcpy(object+AT_STEP_LIMITED,&whole[steps],4);
    *(uint32_t*)(object+AT_DIVISOR)=0; /* the client resets it now and then */

    if(first){} /* there is no frame before it to measure */
    else if(elapsed>from_us(FR_LOADING_MS*1000u)){report.loads++;current.loading++;}
    else{
        uint32_t half=(uint32_t)(work*2000/second),ms=(uint32_t)(elapsed*1000/second);
        report.frames_at[report.target]++;report.time_at[report.target]+=elapsed;report.work_at[report.target]+=work;
        report.work_half_ms[report.target][half<FR_BUCKETS?half:FR_BUCKETS-1]++;
        report.frame_ms[report.target][ms<FR_BUCKETS?ms:FR_BUCKETS-1]++;
        report.played+=elapsed;report.moved+=(steps*unit)>>8;
        if((elapsed<<8)*2>(report.target==AT_60?unit:unit*2)*3){report.late[report.target]++;current.late++;}
        current.frames++;current.work+=work;current.steps+=steps;if(elapsed>current.longest)current.longest=elapsed;
    }
    uint32_t options=shared->options,part=part_of(now,options,world);BOOL turn=part!=report.part;
    report.target=target;report.hold=hold;report.world=world;report.part=part;LsbFrameRatePart=part;
    sight_next_frame(options&OPTION_VISIBILITY&&part!=PART_NO_VISIBILITY);
    close_window(now,mode,world,turn);
    if(turn||now-published>=second/4)publish(now);
}
/* The replaced instruction is `fld dword [60.0]`, with the frame object in esi.
 * Everything else is given back exactly as it was. Windows calls may use the SSE
 * registers. None of the code in between touches the floating point stack. */
extern void fr_pace(void) __asm__("fr_pace");
static const float sixty __asm__("fr_sixty") __attribute__((used))=60.0f;
__asm__(
    ".text\n.p2align 4\n.globl fr_pace\nfr_pace:\n"
    "\tpushfl\n\tpushal\n\tmovl %esp,%ebp\n\tandl $-16,%esp\n\tsubl $144,%esp\n\tcld\n"
    "\tmovaps %xmm0,(%esp)\n\tmovaps %xmm1,16(%esp)\n\tmovaps %xmm2,32(%esp)\n\tmovaps %xmm3,48(%esp)\n"
    "\tmovaps %xmm4,64(%esp)\n\tmovaps %xmm5,80(%esp)\n\tmovaps %xmm6,96(%esp)\n\tmovaps %xmm7,112(%esp)\n\tstmxcsr 128(%esp)\n"
    "\tsubl $12,%esp\n\tpushl %esi\n\tcall fr_frame\n\taddl $16,%esp\n"
    "\tmovaps (%esp),%xmm0\n\tmovaps 16(%esp),%xmm1\n\tmovaps 32(%esp),%xmm2\n\tmovaps 48(%esp),%xmm3\n"
    "\tmovaps 64(%esp),%xmm4\n\tmovaps 80(%esp),%xmm5\n\tmovaps 96(%esp),%xmm6\n\tmovaps 112(%esp),%xmm7\n\tldmxcsr 128(%esp)\n"
    "\tmovl %ebp,%esp\n\tpopal\n\tpopfl\n\tflds fr_sixty\n\tret\n");

/* The client polls its worker threads with Sleep(1). The first waits in a row
 * are short, because most work is done within microseconds; a longer wait is
 * back at one millisecond after twenty steps. Only for the game's own thread. */
static void (WINAPI *client_sleep)(DWORD);
static void WINAPI short_sleep(DWORD ms){
    static uint64_t ended;static uint32_t row;
    if(ms!=1||!pacing||report.unavailable||GetCurrentThreadId()!=game_thread){client_sleep(ms);return;}
    row=ended&&clock_now()-ended<from_us(500)?row+1:0;
    if(row<20){report.short_waits++;sleep_ticks(from_us(row<8?50:200));}
    else{report.full_waits++;client_sleep(1);}
    ended=clock_now();
}
static BOOL shorten_sleep(void **target,const char *dll,const char *name,uint32_t ordinal,unsigned module){
    (void)dll;(void)ordinal;(void)module;
    if(!name||strcmp(name,"Sleep")||*target==(void*)short_sleep)return FALSE;
    client_sleep=(void (WINAPI*)(DWORD))*target;return redirect(target,(void*)short_sleep);
}

/* Byte shapes in the client's code; -1 stands for any byte. */
static const int16_t pacer_shape[]={0xd9,0x5e,0x2c,0xd9,0x05,-1,-1,-1,-1,0xd8,0x76,0x28};
static const int16_t divisor_shape[]={0x81,0xec,0x00,0x01,0x00,0x00,0x3b,0xc1,0x74,0x21,0x8b,0x0d,-1,-1,-1,-1};
static const int16_t character_shape[]={0xa1,-1,-1,-1,-1,0x8d,0x94,0x88,-1,-1,-1,-1,0x89,0x90,-1,-1,-1,-1,0xe9};
#define FIND(shape,count) find(base,size,shape,sizeof(shape)/sizeof(*shape),count)
static BYTE *find(BYTE *base,DWORD size,const int16_t *shape,unsigned length,unsigned *count){
    BYTE *first=NULL,*at=base;*count=0;
    while(at<base+size){
        MEMORY_BASIC_INFORMATION region;if(!VirtualQuery(at,&region,sizeof(region))||!region.RegionSize)break;
        BYTE *end=(BYTE*)region.BaseAddress+region.RegionSize;if(end>base+size)end=base+size;
        if(region.State==MEM_COMMIT&&(region.Protect&(PAGE_EXECUTE_READ|PAGE_EXECUTE_READWRITE|PAGE_EXECUTE_WRITECOPY)))
            for(BYTE *p=at;p+length<=end;p++){
                if(!(p=memchr(p,shape[0],(size_t)(end-p)-length+1)))break;
                unsigned n=1;while(n<length&&(shape[n]<0||p[n]==shape[n]))n++;
                if(n==length){if(!first)first=p;++*count;}
            }
        at=end;
    }
    return first;
}
/* An address inside the client's image that can be read as four bytes. */
static void *inside(BYTE *base,DWORD size,const BYTE *operand){
    uint32_t address;memcpy(&address,operand,4);
    return address-(uint32_t)base<size-3?(void*)address:NULL;
}
static uint32_t attach(HMODULE main){
    IMAGE_NT_HEADERS32 *nt=headers(main);if(!nt)return NO_MODULE;
    BYTE *base=(BYTE*)main;DWORD size=nt->OptionalHeader.SizeOfImage;unsigned count;
    BYTE *place=FIND(pacer_shape,&count);if(count!=1)return NO_PACER;
    const float *constant=inside(base,size,place+5);
    if(!constant||memcmp(constant,&sixty,4))return NO_CONSTANT;
    BYTE *code=FIND(divisor_shape,&count);
    if(!code||!(frame_object=inside(base,size,code+12)))return NO_DIVISOR;
    if((code=FIND(character_shape,&count))&&(character=inside(base,size,code+1)))report.state|=STATE_WORLD_KNOWN;
    /* `fld dword [60.0]` becomes a call of the same length. The game's loop has
     * not started yet, and it runs on this very thread. */
    BYTE call[6]={0xe8,0,0,0,0,0x90};int32_t distance=(int32_t)((BYTE*)fr_pace-(place+8));memcpy(call+1,&distance,4);
    DWORD old,unused;place+=3;
    if(!VirtualProtect(place,sizeof(call),PAGE_EXECUTE_READWRITE,&old))return NO_ACCESS;
    memcpy(place,call,sizeof(call));VirtualProtect(place,sizeof(call),old,&unused);
    FlushInstructionCache(GetCurrentProcess(),place,sizeof(call));
    if(imports(main,0,shorten_sleep))report.state|=STATE_SHORT_WAITS;
    return OK;
}
static void game_ready(HMODULE main,HMODULE core,HMODULE entry){
    (void)entry;
    if(!shared||report.state&STATE_ATTACHED||report.unavailable)return;
    crash_main_thread=GetCurrentThreadId();
    if(!second)report.unavailable=NO_CLOCK;
    else{
        if((report.unavailable=attach(main))==OK){report.state|=STATE_ATTACHED;sight_ready(main);}
        /* These do not depend on the version of the client. */
        if(core&&under_wine())chores_ready(main,core,GetModuleHandleW(L"dinput8.dll"),net_module());
    }
    publish(second?clock_now():0);
}

__declspec(dllexport) void WINAPI LsbFrameRate(void){}
/* App-owned fixture entry; a real launch attaches through the COM classes. */
__declspec(dllexport) void WINAPI LsbFrameRateModules(HMODULE main){game_ready(main,NULL,NULL);}
__declspec(dllexport) void WINAPI LsbFrameRateChores(HMODULE main,HMODULE core,HMODULE input,HMODULE net,DWORD fresh_ms){
    if(!shared||!second)return;
    if(fresh_ms)net_fresh_ms=fresh_ms;
    chores_ready(main,core,input,net);
}
__declspec(dllexport) void WINAPI LsbFrameRatePublish(void){if(shared&&second)publish(clock_now());}
BOOL WINAPI DllMain(HINSTANCE dll,DWORD reason,LPVOID reserved){
    (void)reserved;
    if(reason==DLL_PROCESS_ATTACH){
        DisableThreadLibraryCalls(dll);shared=map_shared(L"LSB_FRAME_RATE",sizeof(Report));
        if(!shared)return TRUE; /* Nobody asked for it: leave the process alone. */
        LARGE_INTEGER frequency;
        if(QueryPerformanceFrequency(&frequency)&&frequency.QuadPart>=1000000&&frequency.QuadPart<=100000000){
            second=(uint64_t)frequency.QuadPart;margin=from_us(200);
        }
        report.ticks_per_second=second;report.process=GetCurrentProcessId();report.state=STATE_LOADED;
        crash_watch(&shared->crash);watch_loader();publish(0);
    }
    if(reason==DLL_PROCESS_DETACH&&shared){report.state|=STATE_FINISHED;publish(0);}
    return TRUE;
}
