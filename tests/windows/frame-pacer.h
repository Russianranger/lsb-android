/* App-owned model of the client's frame pacer for the frame rate tests. It does
 * what docs/frame-rate-0.10.0.md describes: average four frames, cut off the
 * fraction, clamp to the divisor, store, and wait with Sleep and GetLocalTime.
 * A small world moves by the stored step, so its speed can be compared with the
 * clock. Nothing here comes from the game; only the byte shapes that
 * windows/frame-rate.c looks for are the same. */
#ifndef LSB_FRAME_PACER_H
#define LSB_FRAME_PACER_H
#include <windows.h>
#include <math.h>
#include <stddef.h>
#include <stdint.h>

typedef struct {uint8_t unknown[0x28];float step,limited;uint32_t divisor,frames,sixtieths;float rate;} Frame;
_Static_assert(offsetof(Frame,step)==0x28&&offsetof(Frame,divisor)==0x30&&offsetof(Frame,rate)==0x3c,"layout");
static Frame paced={.step=2,.limited=2,.divisor=2};
static Frame *volatile object_pointer __asm__("model_pointer") __attribute__((used))=&paced;
static volatile uint32_t character __asm__("model_character") __attribute__((used))=1; /* zero in the lobby */
static const float sixty __asm__("model_sixty") __attribute__((used))=60.0f;
/* The end of the pacer: st(0) goes to the limited step, then 60 over the step.
 * The code that reads the divisor and the character pointer never runs here. */
extern void pacer_end(void) __asm__("model_end");
extern uint8_t divisor_code[] __asm__("model_divisor");
__asm__(".text\n"
    "model_end:\n\t.byte 0xd9,0x5e,0x2c,0xd9,0x05\n\t.long model_sixty\n\t.byte 0xd8,0x76,0x28\n\tfstps 0x3c(%esi)\n\tret\n"
    "model_divisor:\n\t.byte 0x81,0xec,0,1,0,0,0x3b,0xc1,0x74,0x21,0x8b,0x0d\n\t.long model_pointer\n\tret\n"
    "\t.byte 0xa1\n\t.long model_character\n\t.byte 0x8d,0x94,0x88,1,2,3,4,0x89,0x90,5,6,7,8,0xe9,0,0,0,0\n");

static void (*pacer)(void)=pacer_end;
static double now_ms(void){static double rate;LARGE_INTEGER n;if(!rate){QueryPerformanceFrequency(&n);rate=(double)n.QuadPart;}QueryPerformanceCounter(&n);return (double)n.QuadPart*1000/rate;}
static void burn(double ms){double end=now_ms()+ms;while(now_ms()<end){}}
static double local_ms(void){SYSTEMTIME t;GetLocalTime(&t);return ((t.wHour*60.0+t.wMinute)*60+t.wSecond)*1000+t.wMilliseconds;}
/* The client's own pacing, once per frame. */
static void pace(Frame *f){
    static double last,history[4];static unsigned at;double sixtieths;
    for(;;){
        double now=local_ms(),passed=now-last;if(passed<0)passed+=86400000;
        sixtieths=passed*0.06;
        if(!last||sixtieths>=f->divisor){if(!last)sixtieths=f->divisor;last=now;break;}
        Sleep(1);
    }
    history[at++&3]=sixtieths;
    double average=(history[0]+history[1]+history[2]+history[3])/4,step=floor(average);
    if(step<f->divisor)step=f->divisor;
    f->step=(float)step;float limited=(float)(step>20?20:step);f->frames++;
    __asm__ volatile("flds %1\n\tcall *%2"::"S"(f),"m"(limited),"r"(pacer):"eax","ecx","edx","memory","cc","st");
}
static float step_of(const Frame *f){return f->step<1?1:f->step;} /* the client's getter */
#endif
