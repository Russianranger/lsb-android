/* Which characters can be seen, without waiting for the graphics chip.
 *
 * Before the client draws a character, it checks every few frames whether something
 * stands in front of it. It draws a small test picture of 16 by 16 pixels, copies it
 * and reads the copy at once. The graphics chip works behind the program, so each of
 * these readings stops the game until the chip has caught up. In a busy place that
 * happens many times per frame.
 *
 * Here the client gets the picture of the same character's last check, which is long
 * finished, and the new one is kept for the next check. So an answer is a few frames
 * old. A character that has not been checked before counts as visible: if something
 * stands in front of it, the picture on the screen is right anyway. And one goes out of
 * sight only after two checks in a row say so.
 *
 * The client's own copy is always made as well. Whatever does not look exactly like
 * such a check gets that one, and waits as before: another size, another thread, a
 * second check of the same character in one frame, or a reading whose character is not
 * known. The character is the object that the client works with at that moment. It is in
 * one of the registers that a function must keep, and it points to the copy.
 *
 * Only an import slot and four entries of Direct3D's method tables change, in memory.
 * Included by frame-rate.c; what leaves the process are counts and times. */
#ifndef LSB_VISIBILITY_H
#define LSB_VISIBILITY_H
#include <d3d8.h>

#define SIGHT_SIDE 16u
#define SIGHT_PLACES 512u    /* for characters, in rows of SIGHT_ROW */
#define SIGHT_ROW 16u
#define SIGHT_PICTURES 4u    /* per character, enough for a check in every frame */
#define SIGHT_DONE 3u        /* frames after which the chip is finished: DXVK lets it fall two behind */
#define SIGHT_FRESH 600u     /* frames after which an old answer says nothing any more */
#define SIGHT_SLOW_US 300u
#define SIGHT_BIT 0x80u      /* the bit of a pixel that the client counts */

enum {SIGHT_WATCHED=1,SIGHT_ANSWERED=2,SIGHT_FAILED=4};
typedef struct {IDirect3DSurface8 *surface;uint32_t frame;} Picture; /* frame zero: nothing in it */
typedef struct {uint32_t owner,frame,uses;Picture picture[SIGHT_PICTURES];uint8_t shown,shared;} Character;

static Character sight_character[SIGHT_PLACES];
static uint32_t sight_frame=SIGHT_FRESH;     /* counts frames; larger than any age at the start */
static BOOL sight_on;                        /* decided once per frame */
static uint32_t sight_made;                  /* pictures here, each with one reference to the device */
static IDirect3DDevice8 *sight_watched;
static IDirect3DSurface8 *sight_waiting,*sight_given,*sight_timed;
static uint32_t sight_picture[SIGHT_SIDE*SIGHT_SIDE]; /* what the client reads */

static IDirect3D8 *(WINAPI *ask_direct3d)(UINT);
static HRESULT (WINAPI *ask_device)(IDirect3D8*,UINT,D3DDEVTYPE,HWND,DWORD,D3DPRESENT_PARAMETERS*,IDirect3DDevice8**);
static ULONG (WINAPI *ask_device_release)(IDirect3DDevice8*);
static HRESULT (WINAPI *ask_copy)(IDirect3DDevice8*,IDirect3DSurface8*,const RECT*,UINT,IDirect3DSurface8*,const POINT*);
static HRESULT (WINAPI *ask_lock)(IDirect3DSurface8*,D3DLOCKED_RECT*,const RECT*,DWORD);
static HRESULT (WINAPI *ask_unlock)(IDirect3DSurface8*);

static HRESULT (WINAPI *ask_picture)(IDirect3DDevice8*,UINT,UINT,D3DFORMAT,IDirect3DSurface8**);

/* Method tables belong to Direct3D: one for all objects of a kind. An entry is taken once.
 * After that, the recorder may have put itself around it. */
static BOOL take_method(void *object,size_t offset,void *replacement,void **original){
    static void **taken[8];static unsigned count;
    void **slot=(void**)(void*)(*(BYTE**)object+offset);
    for(unsigned n=0;n<count;n++)if(taken[n]==slot)return TRUE;
    if(*original||count>=8)return FALSE; /* a second table: leave it alone */
    *original=*slot;if(!redirect(slot,replacement)){*original=NULL;return FALSE;}
    taken[count++]=slot;return TRUE;
}
#define TAKE_METHOD(object,type,member,replacement,original) take_method(object,offsetof(type,member),(void*)replacement,(void**)&original)

/* ---- Who is it? ---- */
static BOOL sight_points(uint32_t object,uint32_t offset,uint32_t target){
    MEMORY_BASIC_INFORMATION m;uint32_t at=object+offset;
    if(object<65536||object&3||object>0xffffff00u||!VirtualQuery((void*)at,&m,sizeof(m))||m.State!=MEM_COMMIT||
        !(m.Protect&(PAGE_READWRITE|PAGE_WRITECOPY|PAGE_EXECUTE_READWRITE|PAGE_EXECUTE_WRITECOPY))||m.Protect&PAGE_GUARD)return FALSE;
    return at-(uint32_t)m.BaseAddress+4<=m.RegionSize&&*(const uint32_t*)at==target;
}
static uint32_t sight_owner(const uint32_t *kept,uint32_t target){
    /* Where it was the last time comes first: a register, and which word of the object. */
    static unsigned place=3|1<<2;uint32_t low,high;
    __asm__("movl %%fs:4,%0\n\tmovl %%fs:8,%1":"=r"(high),"=r"(low)); /* the stack holds the address as well, as an argument */
    if(kept[place&3]-low>=high-low&&sight_points(kept[place&3],(place>>2)*4,target))return kept[place&3];
    static const uint8_t offsets[]={1,0,2,3};
    for(unsigned n=0;n<sizeof(offsets);n++)for(unsigned r=0;r<4;r++)
        if(kept[r]-low>=high-low&&sight_points(kept[r],offsets[n]*4u,target)){place=r|(unsigned)offsets[n]<<2;return kept[r];}
    return 0;
}
/* Its place here, or the one in its row that nobody has asked about for the longest time. */
static Character *sight_find(uint32_t owner){
    Character *row=&sight_character[((owner>>4)*2654435761u>>16)%(SIGHT_PLACES/SIGHT_ROW)*SIGHT_ROW],*to=NULL;
    for(Character *c=row;c<row+SIGHT_ROW;c++){
        if(c->owner==owner)return c;
        if(!to||(to->owner&&(!c->owner||c->frame<to->frame)))to=c;
    }
    report.sight.characters++;to->owner=owner;to->frame=to->uses=0;to->shown=to->shared=0;
    for(unsigned n=0;n<SIGHT_PICTURES;n++)to->picture[n].frame=0; /* the pictures themselves stay for the new one */
    return to;
}

/* ---- Pictures ---- */
static BOOL sight_read(const Picture *p,BOOL *visible){
    D3DLOCKED_RECT area;uint64_t begun=clock_now();
    if(FAILED(ask_lock(p->surface,&area,NULL,D3DLOCK_READONLY)))return FALSE;
    uint32_t us=to_ns(clock_now()-begun)/1000,any=0;
    for(unsigned y=0;y<SIGHT_SIDE;y++){
        const uint32_t *row=(const uint32_t*)(const void*)((const BYTE*)area.pBits+(int)y*area.Pitch);
        for(unsigned x=0;x<SIGHT_SIDE;x++)any|=sight_picture[y*SIGHT_SIDE+x]=row[x];
    }
    ask_unlock(p->surface);
    report.sight.answer_us+=us;if(us>report.sight.slowest_us)report.sight.slowest_us=us;
    if(us>SIGHT_SLOW_US)report.sight.slow++;
    *visible=(any&SIGHT_BIT)!=0;return TRUE;
}
/* The newest picture that is finished, and the finished one before it. */
static void sight_answers(Character *c,Picture **newest,Picture **before){
    *newest=*before=NULL;
    for(unsigned n=0;n<SIGHT_PICTURES;n++){
        Picture *p=&c->picture[n];uint32_t age=sight_frame-p->frame;
        if(!p->frame||age<SIGHT_DONE||age>SIGHT_FRESH)continue;
        if(!*newest||p->frame>(*newest)->frame){*before=*newest;*newest=p;}
        else if(!*before||p->frame>(*before)->frame)*before=p;
    }
}
static void sight_keep(IDirect3DDevice8 *device,IDirect3DSurface8 *target,Character *c,const Picture *newest){
    /* Over the oldest one, but never over an unfinished one or the last answer, as long as there is room. */
    Picture *to=NULL,*room=NULL,*last=&c->picture[0];
    for(unsigned n=0;n<SIGHT_PICTURES;n++){
        Picture *p=&c->picture[n];
        if(!p->surface){if(!room)room=p;continue;}
        if(!last->surface||p->frame<last->frame)last=p;
        if(p!=newest&&(!p->frame||sight_frame-p->frame>=SIGHT_DONE)&&(!to||p->frame<to->frame))to=p;
    }
    if(!to&&room){
        if(SUCCEEDED(ask_picture(device,SIGHT_SIDE,SIGHT_SIDE,D3DFMT_A8R8G8B8,&room->surface))&&room->surface){sight_made++;to=room;}
        else{room->surface=NULL;report.sight.state|=SIGHT_FAILED;}
    }
    if(!to)to=last->surface?last:NULL;
    if(!to)return;
    to->frame=SUCCEEDED(ask_copy(device,target,NULL,0,to->surface,NULL))?sight_frame:0;
    if(!to->frame)report.sight.lost++;
}

/* ---- The check ---- */
static HRESULT WINAPI sight_lock(IDirect3DSurface8 *self,D3DLOCKED_RECT *area,const RECT *part,DWORD flags){
    if(self==sight_waiting&&area&&flags==D3DLOCK_READONLY&&GetCurrentThreadId()==game_thread&&
        (!part||(part->left>=0&&part->top>=0&&part->left<(LONG)SIGHT_SIDE&&part->top<(LONG)SIGHT_SIDE))){
        sight_waiting=NULL;sight_given=self;
        area->Pitch=SIGHT_SIDE*4;area->pBits=sight_picture+(part?(unsigned)part->top*SIGHT_SIDE+(unsigned)part->left:0);
        return D3D_OK;
    }
    if(self!=sight_timed||GetCurrentThreadId()!=game_thread)return ask_lock(self,area,part,flags);
    /* The client's own reading of a check: what it costs is what this file is about. */
    sight_timed=NULL;uint64_t begun=clock_now();HRESULT result=ask_lock(self,area,part,flags);uint32_t us=to_ns(clock_now()-begun)/1000;
    if(report.sight.exact_us<0xf0000000u){report.sight.exact++;report.sight.exact_us+=us;} /* more than an hour of waiting says enough */
    return result;
}
static HRESULT WINAPI sight_unlock(IDirect3DSurface8 *self){
    if(self==sight_given&&GetCurrentThreadId()==game_thread){sight_given=NULL;return D3D_OK;}
    return ask_unlock(self);
}
static BOOL sight_small(IDirect3DSurface8 *target){
    D3DSURFACE_DESC d;
    return target&&SUCCEEDED(target->lpVtbl->GetDesc(target,&d))&&d.Width==SIGHT_SIDE&&d.Height==SIGHT_SIDE&&
        d.Format==D3DFMT_A8R8G8B8&&d.Usage&D3DUSAGE_RENDERTARGET;
}
static void sight_check(IDirect3DDevice8 *device,IDirect3DSurface8 *target,const uint32_t *kept){
    if(!TAKE_METHOD(target,IDirect3DSurface8Vtbl,LockRect,sight_lock,ask_lock)||!TAKE_METHOD(target,IDirect3DSurface8Vtbl,UnlockRect,sight_unlock,ask_unlock))return;
    report.sight.checks++;sight_timed=target;
    if(!sight_on)return;
    uint32_t owner=sight_owner(kept,(uint32_t)target);if(!owner){report.sight.nobody++;return;}
    Character *c=sight_find(owner);
    if(c->frame==sight_frame){
        /* The pictures belong to the first check of each frame. An object that is used over and over
         * is not one character. */
        report.sight.twice++;if(++c->uses>=3)c->shared=1;
        return;
    }
    c->frame=sight_frame;c->uses=1;if(c->shared)return;
    Picture *newest,*before;BOOL visible=TRUE;sight_answers(c,&newest,&before);
    if(newest){
        if(!sight_read(newest,&visible))return;
        if(!visible&&c->shown&&before){ /* out of sight for the first time: once more as it was */
            BOOL still;c->shown=0;if(!sight_read(before,&still))return;
            report.sight.held++;
        }else c->shown=visible!=0;
        report.sight.answered++;report.sight.state|=SIGHT_ANSWERED;
    }else{
        for(unsigned n=0;n<SIGHT_SIDE*SIGHT_SIDE;n++)sight_picture[n]=0xffffffffu;
        report.sight.first++;c->shown=0;
    }
    sight_keep(device,target,c,newest);
    sight_waiting=target;sight_timed=NULL;
}
static __attribute__((used,cdecl,noinline)) HRESULT sight_copied(const uint32_t *saved) __asm__("sight_copied");
static HRESULT sight_copied(const uint32_t *saved){
    /* ebx, esi, edi, ebp, the return address, and then the call's own arguments */
    IDirect3DDevice8 *device=(IDirect3DDevice8*)saved[5];IDirect3DSurface8 *target=(IDirect3DSurface8*)saved[9];
    HRESULT result=ask_copy(device,(IDirect3DSurface8*)saved[6],(const RECT*)saved[7],saved[8],target,(const POINT*)saved[10]);
    if(GetCurrentThreadId()!=game_thread)return result;
    sight_waiting=sight_given=sight_timed=NULL;
    if(SUCCEEDED(result)&&pacing&&device==sight_watched&&sight_small(target))sight_check(device,target,saved);
    return result;
}
extern void sight_copy(void) __asm__("sight_copy");
__asm__(
    ".text\n.p2align 4\n.globl sight_copy\nsight_copy:\n"
    "\tpushl %ebp\n\tpushl %edi\n\tpushl %esi\n\tpushl %ebx\n\tmovl %esp,%eax\n\tpushl %eax\n\tcall sight_copied\n\taddl $4,%esp\n"
    "\tpopl %ebx\n\tpopl %esi\n\tpopl %edi\n\tpopl %ebp\n\tret $24\n");

/* ---- From the start to the end of the device ---- */
static void sight_forget(void){
    /* Releasing the last picture can end the device, which asks sight_released() again. */
    sight_made=0;sight_waiting=sight_given=sight_timed=NULL;
    for(unsigned i=0;i<SIGHT_PLACES;i++){
        Character *c=&sight_character[i];c->owner=0;
        for(unsigned n=0;n<SIGHT_PICTURES;n++){
            IDirect3DSurface8 *s=c->picture[n].surface;c->picture[n].surface=NULL;c->picture[n].frame=0;
            if(s)s->lpVtbl->Release(s);
        }
    }
}
static ULONG WINAPI sight_released(IDirect3DDevice8 *device){
    ULONG left=ask_device_release(device);
    /* Only the pictures here still hold it: the client is done, and the device has to end now, as it would without them. */
    if(!left||left!=sight_made||device!=sight_watched)return left;
    sight_watched=NULL;sight_forget();return 0;
}
static HRESULT WINAPI sight_device(IDirect3D8 *self,UINT adapter,D3DDEVTYPE type,HWND window,DWORD behavior,D3DPRESENT_PARAMETERS *mode,IDirect3DDevice8 **out){
    HRESULT result=ask_device(self,adapter,type,window,behavior,mode,out);
    if(SUCCEEDED(result)&&out&&*out&&TAKE_METHOD(*out,IDirect3DDevice8Vtbl,CopyRects,sight_copy,ask_copy)&&
        TAKE_METHOD(*out,IDirect3DDevice8Vtbl,Release,sight_released,ask_device_release)){
        if(!ask_picture)ask_picture=(*out)->lpVtbl->CreateImageSurface;
        sight_watched=NULL;sight_forget();sight_watched=*out;report.sight.state|=SIGHT_WATCHED;
    }
    return result;
}
static IDirect3D8 *WINAPI sight_direct3d(UINT version){
    IDirect3D8 *d3d=ask_direct3d(version);
    if(d3d)TAKE_METHOD(d3d,IDirect3D8Vtbl,CreateDevice,sight_device,ask_device);
    return d3d;
}
static void sight_ready(HMODULE main){take_import(main,"Direct3DCreate8",(void*)sight_direct3d,(void**)&ask_direct3d);}
static INTEGER void sight_next_frame(BOOL on){sight_frame++;sight_on=on;}
#endif
