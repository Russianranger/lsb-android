/* Where the game was when it stopped by itself.
 *
 * Windows shows every error of the process to this handler. It keeps one note in the shared
 * report and lets the error take its usual course. A program can also expect an error and go
 * on, so the note says something only if the game ended.
 *
 * A note holds the kind of error, and places as the name of a module with an offset into it:
 * where the error was, and what looks like the calls that led there. Never an address, a
 * path, or anything that the game had in memory. */
#ifndef LSB_CRASH_NOTE_H
#define LSB_CRASH_NOTE_H
#include "game-modules.h"

#define CRASH_PLACES 8u
#define CRASH_STACK 1024u /* words of the stack that are looked at */
#define CRASH_LOOKS 100u  /* a program that lives with its errors must not wait for this every time */
enum {CRASH_READING=1,CRASH_WRITING=2,CRASH_RUNNING=4,CRASH_NEAR_ZERO=8,CRASH_MAIN_THREAD=16};
typedef struct {uint32_t count,code,kind,places;struct {char module[24];uint32_t offset;} place[CRASH_PLACES];} CrashNote;
_Static_assert(sizeof(CrashNote)==240,"layout");

static CrashNote *crash_note;
static HMODULE crash_program;
static DWORD crash_main_thread;
static volatile LONG crash_busy;

/* The bytes at an address, if they can be read. Reading them must not cause the next error. */
static const BYTE *crash_bytes(uint32_t address,uint32_t size,MEMORY_BASIC_INFORMATION *m){
    if(!VirtualQuery((void*)address,m,sizeof(*m))||m->State!=MEM_COMMIT||m->Type!=MEM_IMAGE||m->Protect&(PAGE_NOACCESS|PAGE_GUARD|PAGE_EXECUTE))return NULL;
    return address-(uint32_t)m->BaseAddress+size<=m->RegionSize?(const BYTE*)address:NULL;
}
static void crash_name(char *out,HMODULE module){
    const char *name=module==crash_program?"loader":"unnamed";MEMORY_BASIC_INFORMATION m;uint32_t base=(uint32_t)module;
    IMAGE_NT_HEADERS32 *nt=crash_bytes(base,sizeof(IMAGE_DOS_HEADER),&m)&&m.RegionSize>=1024?headers(module):NULL;
    if(module!=crash_program&&nt&&crash_bytes((uint32_t)nt,sizeof(*nt),&m)){
        uint32_t size=nt->OptionalHeader.SizeOfImage,at=nt->OptionalHeader.DataDirectory[IMAGE_DIRECTORY_ENTRY_EXPORT].VirtualAddress;
        const IMAGE_EXPORT_DIRECTORY *e=at&&at<size?(const IMAGE_EXPORT_DIRECTORY*)(const void*)crash_bytes(base+at,sizeof(*e),&m):NULL;
        const char *text=e&&e->Name<size?(const char*)crash_bytes(base+e->Name,24,&m):NULL;
        if(text)name=text;
    }
    unsigned n=0;
    for(;n<23&&((name[n]>='0'&&name[n]<='9')||(name[n]>='a'&&name[n]<='z')||(name[n]>='A'&&name[n]<='Z')||name[n]=='.'||name[n]=='_'||name[n]=='-');n++)out[n]=name[n];
    memset(out+n,0,24-n);
}
static BOOL crash_place(uint32_t address,BOOL returned_to){
    CrashNote *note=crash_note;MEMORY_BASIC_INFORMATION m;
    const BYTE *code=crash_bytes(address,1,&m);
    BOOL found=code&&m.Protect&(PAGE_EXECUTE_READ|PAGE_EXECUTE_READWRITE|PAGE_EXECUTE_WRITECOPY);
    if(returned_to){
        /* A return address follows a call instruction: with a fixed distance, or through a register or a pointer. */
        if(!found||address-(uint32_t)m.BaseAddress<7)return FALSE;
#define THROUGH(n) (code[-(n)]==0xff&&(code[1-(n)]&0x38)==0x10)
        if(code[-5]!=0xe8&&!THROUGH(2)&&!THROUGH(3)&&!THROUGH(4)&&!THROUGH(6)&&!THROUGH(7))return FALSE;
#undef THROUGH
    }
    if(note->places>=CRASH_PLACES)return FALSE;
    /* Outside every module there is no place to name, and the bare address stays here. */
    if(found){crash_name(note->place[note->places].module,(HMODULE)m.AllocationBase);note->place[note->places].offset=address-(uint32_t)m.AllocationBase;}
    note->places++;return TRUE;
}
static LONG CALLBACK crash_seen(EXCEPTION_POINTERS *error){
    const EXCEPTION_RECORD *record=error->ExceptionRecord;CrashNote *note=crash_note;
    /* Only errors of the system. C++ and debugger messages have other numbers. */
    if(!note||record->ExceptionCode>>28!=0xc||InterlockedExchange(&crash_busy,1))return EXCEPTION_CONTINUE_SEARCH;
    uint32_t kind=GetCurrentThreadId()==crash_main_thread?CRASH_MAIN_THREAD:0;
    memset(note->place,0,sizeof(note->place));note->places=0;note->code=record->ExceptionCode;
    if(record->ExceptionCode==EXCEPTION_ACCESS_VIOLATION&&record->NumberParameters>=2){
        kind|=record->ExceptionInformation[0]==1?CRASH_WRITING:record->ExceptionInformation[0]==8?CRASH_RUNNING:CRASH_READING;
        if(record->ExceptionInformation[1]<65536)kind|=CRASH_NEAR_ZERO;
    }
    note->kind=kind;
    if(record->ExceptionCode!=EXCEPTION_STACK_OVERFLOW){ /* which leaves no room for a closer look */
        uint32_t low,high,from=error->ContextRecord->Esp;
        __asm__("movl %%fs:4,%0\n\tmovl %%fs:8,%1":"=r"(high),"=r"(low)); /* this thread's stack */
        crash_place((uint32_t)record->ExceptionAddress,FALSE);
        if(note->count<CRASH_LOOKS&&!(from&3)&&from>=low&&from<high)
            for(uint32_t n=0;n<CRASH_STACK&&from+n*4+4<=high&&note->places<CRASH_PLACES;n++){
                uint32_t value=((const uint32_t*)from)[n];
                if(value>=65536&&(value<low||value>=high))crash_place(value,TRUE);
            }
    }
    note->count++;InterlockedExchange(&crash_busy,0);
    return EXCEPTION_CONTINUE_SEARCH;
}
static void crash_watch(CrashNote *shared_note){
    crash_program=GetModuleHandleW(NULL);crash_note=shared_note;
    if(!AddVectoredExceptionHandler(0,crash_seen))crash_note=NULL;
}
#endif
