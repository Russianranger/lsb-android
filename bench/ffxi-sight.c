/* Scratch only: the client's own function for a visibility check, from the official main
 * module, runs from its first to its last instruction against windows/visibility.h. Prints
 * places as offsets, a register's name and counts, nothing else. */
#define wmain model_main
#include "visibility-check.c"
#undef wmain
static void say(const char *f,...){va_list a;va_start(a,f);printf("FFXI ");vprintf(f,a);printf("\n");fflush(stdout);va_end(a);}
static const BYTE *module_base;static uint32_t module_size;static BYTE *start,*found;

/* Call the function with an object in ecx, room above for arguments, and get everything back. */
static uint32_t kept_stack __asm__("ffxi_kept") __attribute__((used)),entry __asm__("ffxi_entry") __attribute__((used));
static uint32_t args[64] __asm__("ffxi_args") __attribute__((used)),left_over[5] __asm__("ffxi_left") __attribute__((used)); /* eax, edx, ecx, what the floating point unit says, its number */
extern uint32_t __attribute__((thiscall)) run_check(void*) __asm__("ffxi_run");
__asm__(".text\n.p2align 4\nffxi_run:\n\tpushl %ebx\n\tpushl %ebp\n\tpushl %esi\n\tpushl %edi\n\tmovl %esp,ffxi_kept\n"
    "\tsubl $256,%esp\n\tandl $-16,%esp\n\tmovl %esp,%edi\n\tmovl $ffxi_args,%esi\n\tmovl %ecx,%edx\n\tmovl $64,%ecx\n\tcld\n\trep movsl\n\tmovl %edx,%ecx\n\txorl %eax,%eax\n"
    "\txorl %ebx,%ebx\n\txorl %esi,%esi\n\txorl %edi,%edi\n\txorl %ebp,%ebp\n\tfninit\n\tcall *ffxi_entry\n\tmovl %eax,ffxi_left\n\tmovl %edx,ffxi_left+4\n\tmovl %ecx,ffxi_left+8\n\tfnstsw %ax\n\tmovzwl %ax,%eax\n\tmovl %eax,ffxi_left+12\n\ttestl $0x3800,%eax\n\tje 1f\n\tfistpl ffxi_left+16\n1:\tfninit\n\tmovl ffxi_left,%eax\n\tmovl ffxi_kept,%esp\n\tpopl %edi\n\tpopl %esi\n\tpopl %ebp\n\tpopl %ebx\n\tret\n");

/* A world in which every pointer leads somewhere that listens. An object has 64 words, and
 * each is a surface of its own. A variable of the module may be the device, or know it. */
#define WORDS 1024
#define FAR 16384
static void *surface_methods[64],*device_methods[64];
static struct {void **table;} listener[WORDS],known_device[FAR];
static void *object[WORDS],*variable[FAR],*argument[64][WORDS];
static struct {uint32_t registers[4],device,from,to,locked,flags,count,rects,points;int copies,locks,unlocks,other;const RECT *part;} heard;
static HRESULT WINAPI hear_lock(void *self,D3DLOCKED_RECT *area,const RECT *part,DWORD flags){
    static uint32_t pixels[16*16];heard.locks++;heard.flags=flags;heard.part=part;heard.locked=(uint32_t)self;area->Pitch=64;area->pBits=pixels;return D3D_OK;
}
/* The drawn picture is a texture, whose surface is asked for each time and let go of afterwards. */
static struct {void **table;} drawn_surface={surface_methods};static BOOL real_world;static void *heard_texture;static int levels,releases;
static HRESULT WINAPI hear_level(void *self,UINT level,void **out){
    heard_texture=self;levels++;if(level)heard.other++;
    if(real_world){IDirect3DSurface8_AddRef(drawn);*out=drawn;}else *out=&drawn_surface;
    return D3D_OK;
}
static ULONG WINAPI hear_release(void *self){releases++;(void)self;return 1;}
static HRESULT WINAPI hear_unlock(void *self){heard.unlocks++;if(self!=(void*)heard.locked)heard.other++;return D3D_OK;}
static __attribute__((used,cdecl)) HRESULT hear_copy(const uint32_t *s) __asm__("ffxi_heard");
static HRESULT hear_copy(const uint32_t *s){memcpy(heard.registers,s,16);heard.device=s[5];heard.from=s[6];heard.to=s[9];heard.count=s[8];heard.rects=s[7];heard.points=s[10];heard.copies++;return D3D_OK;}
extern void copy_heard(void) __asm__("ffxi_copy");
__asm__(".text\n.p2align 4\nffxi_copy:\n\tpushl %ebp\n\tpushl %edi\n\tpushl %esi\n\tpushl %ebx\n\tmovl %esp,%eax\n\tpushl %eax\n\tcall ffxi_heard\n\taddl $4,%esp\n\tpopl %ebx\n\tpopl %esi\n\tpopl %edi\n\tpopl %ebp\n\tret $24\n");
static const char *const register_names[]={"ebx","esi","edi","ebp"};
static int word_of(uint32_t value){uint32_t n=(value-(uint32_t)listener)/sizeof(*listener);return n<WORDS&&value==(uint32_t)&listener[n]?(int)n:-1;}

/* What kind of thing a value is, by who gave it out. */
static const char *kind(uint32_t v){
    static char text[4][64];static unsigned turn;char *t=text[turn++%4];uint32_t low,high;__asm__("movl %%fs:4,%0\n\tmovl %%fs:8,%1":"=r"(high),"=r"(low));
    if(v<65536)sprintf(t,"%u",v);
    else if(v-(uint32_t)object<sizeof(object))sprintf(t,"character+%u",(v-(uint32_t)object)/4);
    else if(v-(uint32_t)listener<sizeof(listener))sprintf(t,"[character+%u]",(v-(uint32_t)listener)/(uint32_t)sizeof(*listener));
    else if(v-(uint32_t)variable<sizeof(variable))sprintf(t,"variable+%u",(v-(uint32_t)variable)/4);
    else if(v-(uint32_t)known_device<sizeof(known_device))sprintf(t,"[variable+%u]",(v-(uint32_t)known_device)/(uint32_t)sizeof(*known_device));
    else if(v-(uint32_t)argument<sizeof(argument))sprintf(t,"argument %u",(v-(uint32_t)argument)/(uint32_t)sizeof(argument[0]));
    else if(v==(uint32_t)&drawn_surface)sprintf(t,"the texture's surface");
    else if(v==(uint32_t)device_methods)sprintf(t,"[variable+0]");
    else if(v==(uint32_t)surface_methods)sprintf(t,"methods");
    else if(v-low<high-low)sprintf(t,"stack");
    else if(v-(uint32_t)module_base<module_size)sprintf(t,"module");
    else sprintf(t,"other");
    return t;
}
static LONG CALLBACK seen(EXCEPTION_POINTERS *e){
    static int n;const EXCEPTION_RECORD *r=e->ExceptionRecord;if(n++>=3||r->ExceptionCode>>28!=0xc)return EXCEPTION_CONTINUE_SEARCH;
    uint32_t at=(uint32_t)r->ExceptionAddress,to=r->NumberParameters>=2?(uint32_t)r->ExceptionInformation[1]:0;const CONTEXT *c=e->ContextRecord;
    if(start&&at-(uint32_t)start<0x400)say("error %08lx, 0x%x into the function, after %d copies, %d locks, %d unlocks",r->ExceptionCode,at-(uint32_t)start,heard.copies,heard.locks,heard.unlocks);
    else if(at-(uint32_t)module_base<module_size)say("error %08lx in the module at +0x%x",r->ExceptionCode,at-(uint32_t)module_base);else say("error %08lx outside the module",r->ExceptionCode);
    say("  at address %s; eax %s, ecx %s",kind(to),kind(c->Eax),kind(c->Ecx));say("  edx %s, ebx %s, esi %s",kind(c->Edx),kind(c->Ebx),kind(c->Esi));say("  edi %s, ebp %s",kind(c->Edi),kind(c->Ebp));
    if(heard.copies)say("  copied with device %s, from %s, to %s",kind(heard.device),kind(heard.from),kind(heard.to));
    if(heard.copies)say("  then ebx %s, esi %s, edi %s, ebp %s",kind(heard.registers[0]),kind(heard.registers[1]),kind(heard.registers[2]),kind(heard.registers[3]));
    const uint32_t *w=(const uint32_t*)c->Esp;for(int i=0;i<24;i+=4)say("  stack+%d: %s, %s, %s, %s",i*4,kind(w[i]),kind(w[i+1]),kind(w[i+2]),kind(w[i+3]));
    return EXCEPTION_CONTINUE_SEARCH;
}
/* Does the control find its places in the module itself? */
static int attach_to(HMODULE m,const char *path){
    SetEnvironmentVariableA("LSB_FRAME_RATE",path);
    HANDLE file=CreateFileA(path,GENERIC_READ|GENERIC_WRITE,FILE_SHARE_READ|FILE_SHARE_WRITE,NULL,OPEN_EXISTING,0,NULL),map=CreateFileMappingA(file,NULL,PAGE_READWRITE,0,0,NULL);
    shared=MapViewOfFile(map,FILE_MAP_ALL_ACCESS,0,0,0);HMODULE control=LoadLibraryA("frame-rate.dll");
    void (WINAPI *begin_control)(HMODULE)=(void*)GetProcAddress(control,"LsbFrameRateModules");publish=(void*)GetProcAddress(control,"LsbFrameRatePublish");
    shared[MODE]=1;shared[OPTIONS]=1;begin_control(m);publish();
    say("control attached to the module: state %lu, unavailable %lu",(unsigned long)shared[STATE],(unsigned long)shared[UNAVAILABLE]);
    BYTE *base=(BYTE*)m;IMAGE_NT_HEADERS *nt=(void*)(base+((IMAGE_DOS_HEADER*)m)->e_lfanew);DWORD at=nt->OptionalHeader.DataDirectory[1].VirtualAddress;unsigned imports=0;
    for(IMAGE_IMPORT_DESCRIPTOR *d=(void*)(base+at);at&&d->Name;d++)for(unsigned n=0;((DWORD*)(base+d->OriginalFirstThunk))[n];n++){
        DWORD name=((DWORD*)(base+d->OriginalFirstThunk))[n];if(name&IMAGE_ORDINAL_FLAG32||strcmp((char*)base+name+2,"Direct3DCreate8"))continue;
        HMODULE owner=NULL;GetModuleHandleExA(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS|GET_MODULE_HANDLE_EX_FLAG_UNCHANGED_REFCOUNT,(char*)((DWORD*)(base+d->FirstThunk))[n],&owner);
        imports++;say("its import of Direct3D 8 from %s goes to %s",(char*)base+d->Name,owner==control?"the control":"the system");
    }
    if(!imports)say("the module does not import Direct3D 8");
    return 0;
}

/* The model's characters, told by the module's function. Its object is built as it wants it. */
typedef struct {void *word[WORDS];} Shaped;
static Shaped shaped[CHARACTERS];static int word_to=-1;static uint32_t full=256;static int answer=0; /* 0 to 2: a register, 3: a floating point number, 8 and up: a word of the character */
static uint32_t answer_of(const Shaped *c){return answer<3?left_over[answer]:answer==3?left_over[3]&0x3800?left_over[4]:0:(uint32_t)c->word[answer-8];}
static uint32_t __attribute__((thiscall)) real_reader(Check *c){
    Known *k=(Known*)c;Shaped *o=&shaped[k-known];run_check(o);return answer_of(o)*256/full;
}

int wmain(int argc,WCHAR **argv){
    static char path[MAX_PATH];if(argc<3)return 2;
    WideCharToMultiByte(CP_ACP,0,argv[2],-1,path,MAX_PATH,NULL,NULL);timeBeginPeriod(1);AddVectoredExceptionHandler(0,seen);CoInitialize(NULL);SetDllDirectoryW(argv[1]);
    WCHAR file[MAX_PATH];swprintf(file,MAX_PATH,L"%ls\\FFXiMain.dll",argv[1]);
    HMODULE m=LoadLibraryExW(file,NULL,LOAD_WITH_ALTERED_SEARCH_PATH);if(!m){say("module not loaded, error %lu",GetLastError());return 3;}
    BYTE *base=(BYTE*)m;IMAGE_NT_HEADERS *nt=(void*)(base+((IMAGE_DOS_HEADER*)m)->e_lfanew);module_base=base;module_size=nt->OptionalHeader.SizeOfImage;
    say("module of %08lx, size 0x%lx",nt->FileHeader.TimeDateStamp,nt->OptionalHeader.SizeOfImage);
    if(argc==4)return attach_to(m,path);
    /* The three method calls of a check, by their distance to each other. */
    unsigned matches=0;IMAGE_SECTION_HEADER *s=IMAGE_FIRST_SECTION(nt);
    for(unsigned i=0;i<nt->FileHeader.NumberOfSections;i++)if(s[i].Characteristics&IMAGE_SCN_MEM_EXECUTE)
        for(BYTE *p=base+s[i].VirtualAddress,*end=p+s[i].Misc.VirtualSize-0x80;p<end;p++)
            if(p[0]==0xff&&(p[1]&0xf8)==0x50&&p[2]==0x70){
                BYTE *r=p+3,*l=r+0x1f-3,*u=r+0x6c-3;
                if(l[0]==0xff&&(l[1]&0xf8)==0x50&&l[2]==0x24&&u[0]==0xff&&(u[1]&0xf8)==0x50&&u[2]==0x28){matches++;found=r;}
            }
    if(matches!=1){say("%u places look like a check, not one",matches);return 4;}
    /* Its function starts where the module calls it: the last such place before the copy. */
    BYTE *best=NULL;for(unsigned round=0;round<2;round++)for(unsigned i=0;i<nt->FileHeader.NumberOfSections;i++)if(s[i].Characteristics&IMAGE_SCN_MEM_EXECUTE)
        for(BYTE *p=base+s[i].VirtualAddress,*end=p+s[i].Misc.VirtualSize-5;p<end;p++)if(*p==0xe8){
            BYTE *t=p+5+*(int32_t*)(void*)(p+1);if(t<=found-3&&t>found-0x800){
                if(!round&&t>best)best=t;
                if(round&&t>found-0x100)say("a call to 0x%x before the copy's return",(unsigned)(found-t));
            }
        }
    start=found-3;while(start>found-0x200&&!(((uint32_t)start&15)==0&&(start[-1]==0x90||start[-1]==0xcc||start[-1]==0xc3)))start--;
    say("by its shape it starts 0x%x before that, by its callers 0x%x",(unsigned)(found-start),best?(unsigned)(found-best):0);
    if(best)start=best;
    /* and it ends with the first return after the check */
    for(BYTE *p=found+0x6c;p<found+0x200;p++)if((*p==0xc3||(*p==0xc2&&!p[2]))&&(p[*p==0xc3?1:3]==0x90||p[*p==0xc3?1:3]==0xcc||!((uint32_t)(p+(*p==0xc3?1:3))&15))){say("it returns 0x%x after the check and takes %u bytes of arguments",(unsigned)(p-found-0x6c),*p==0xc3?0:*(uint16_t*)(void*)(p+1));break;}
    say("one check, its copy returns to +0x%lx, 0x%x into its function",(unsigned long)(found-base),(unsigned)(found-start));entry=(uint32_t)start;
    /* The variables that the function names before its copy. */
    uint32_t *variables[8];unsigned named=0,constants=0;
    for(BYTE *p=start;p<found+0x6c&&named<8;p++){uint32_t v=*(uint32_t*)(void*)p-(uint32_t)base;for(unsigned i=0;i<nt->FileHeader.NumberOfSections;i++)
        if(!memcmp(s[i].Name,".data\0",6)&&v>=s[i].VirtualAddress&&v<s[i].VirtualAddress+s[i].Misc.VirtualSize){
            /* a pointer that is loaded, or something whose address is passed on? */
            if(p[-1]==0xa1||(p[-2]==0x8b&&(p[-1]&0xc7)==5))variables[named++]=(uint32_t*)(void*)(base+v);else constants++;
            p+=3;break;}}
    say("up to the end of the check it loads %u variables, and names %u others",named,constants);

    attach(path,0);open_device();
    surface_methods[2]=(void*)hear_release;surface_methods[9]=(void*)hear_lock;surface_methods[10]=(void*)hear_unlock;surface_methods[15]=(void*)hear_level;
    for(unsigned n=0;n<64;n++)device_methods[n]=((void**)*(void**)device)[n];
    device_methods[0]=device_methods;device_methods[28]=(void*)copy_heard;device_methods[2]=(void*)hear_release;device_methods[9]=(void*)hear_lock;device_methods[10]=(void*)hear_unlock;device_methods[15]=(void*)hear_level;
    for(unsigned w=0;w<WORDS;w++){listener[w].table=surface_methods;object[w]=&listener[w];}
    for(unsigned w=0;w<FAR;w++){known_device[w].table=device_methods;variable[w]=w?(void*)&known_device[w]:(void*)device_methods;}
    for(unsigned n=0;n<64;n++){for(unsigned w=0;w<WORDS;w++)argument[n][w]=w?(void*)&known_device[w]:(void*)device_methods;args[n]=(uint32_t)argument[n];}
    uint32_t before[8];for(unsigned n=0;n<named;n++){before[n]=*variables[n];*variables[n]=(uint32_t)variable;}
    /* What does it do with its argument? A line for each of a few. */
    static void *fresh[WORDS];memcpy(fresh,object,sizeof(fresh));static void *fresh_variable[FAR];memcpy(fresh_variable,variable,sizeof(fresh_variable));
    const uint32_t tries[]={1,0};
    for(unsigned t=0;t<sizeof(tries)/4;t++){
        memcpy(object,fresh,sizeof(fresh));memcpy(variable,fresh_variable,sizeof(fresh_variable));memset(&heard,0,sizeof(heard));levels=releases=0;args[0]=tries[t];
        uint32_t got=run_check(object);
        say("argument %s: %d copies, %d locks, %d unlocks, %d levels, %d releases",kind(tries[t]),heard.copies,heard.locks,heard.unlocks,levels,releases);
        say("  device %s, from %s, to %s, read %s",kind(heard.device),kind(heard.from),kind(heard.to),kind(heard.locked));
        const RECT *r=(const RECT*)heard.rects;const POINT *o=(const POINT*)heard.points;
        say("  copies %u parts: %s%s",heard.count,r?"a list in ":"none",r?kind(heard.rects):"");if(r&&heard.count)say("  the first %ld %ld %ld %ld to %ld %ld",r->left,r->top,r->right,r->bottom,o?o->x:-1,o?o->y:-1);
        say("  ebx %s, esi %s, edi %s, ebp %s",kind(heard.registers[0]),kind(heard.registers[1]),kind(heard.registers[2]),kind(heard.registers[3]));
        if(heard.part)say("  part %ld %ld %ld %ld in the %s, flags 0x%lx, returns %s, unit %lx, number %ld",heard.part->left,heard.part->top,heard.part->right,heard.part->bottom,kind((uint32_t)heard.part),(unsigned long)heard.flags,kind(got),(unsigned long)left_over[3],(long)left_over[4]);
        unsigned changed=0;for(unsigned w=0;w<WORDS;w++)if(object[w]!=fresh[w]&&changed++<6)say("  the character's word %u is now %s",w,kind((uint32_t)object[w]));
        changed=0;for(unsigned w=0;w<FAR;w++)if(variable[w]!=fresh_variable[w]&&changed++<6)say("  a variable's word %u is now %s",w,kind((uint32_t)variable[w]));
    }
    if(heard.copies!=1||heard.locks!=1||heard.unlocks!=1||heard.other){say("not a whole check: %d copies, %d locks, %d unlocks, %d other",heard.copies,heard.locks,heard.unlocks,heard.other);return 5;}
    for(unsigned n=0;n<4;n++)say("%s holds %s",register_names[n],heard.registers[n]==(uint32_t)object?"the character":heard.registers[n]==heard.to?"the copy's surface":heard.registers[n]==heard.from?"the drawn surface":!heard.registers[n]?"zero":heard.registers[n]==(uint32_t)variable?"what a variable points to":"something else");
    /* Where each of the four things came from: a word of the character, an argument, or a variable of the module. */
    static Shaped blank;memcpy(&blank,object,sizeof(blank));
    if(levels)say("the drawn picture is the first level of a texture, %s; %d asked, %d let go",kind((uint32_t)heard_texture),levels,releases);
    const struct {const char *name;uint32_t value;void *real;} things[]={{"the device",heard.device,device},{"the drawn surface",heard.from,drawn},{"the copy's target",heard.to,copy},{"what is read",heard.locked,copy}};
    for(unsigned t=0;t<4;t++){
        uint32_t v=things[t].value,which=(v-(uint32_t)argument)/sizeof(argument[0]);int w=word_of(v);unsigned nth=(v-(uint32_t)known_device)/sizeof(*known_device);
        if(v==(uint32_t)&drawn_surface)say("%s is that texture's surface",things[t].name);
        else if(w>=0){say("%s is word %d of the character",things[t].name,w);blank.word[w]=things[t].real;if(t==2)word_to=w;}
        else if(which<64){say("%s is argument %u",things[t].name,which);args[which]=(uint32_t)things[t].real;}
        else if(nth<FAR){say("%s is word %u of a variable's object",things[t].name,nth);variable[nth]=things[t].real;}
        else if(v==(uint32_t)variable){say("%s is a variable of the module itself",things[t].name);for(unsigned n=0;n<named;n++)if(!t)*variables[n]=(uint32_t)device;}
        else{say("%s is something else",things[t].name);return 5;}
    }
    say("it reads with flags 0x%lx, %s%s",(unsigned long)heard.flags,heard.part?"a part":"the whole picture",heard.locked==heard.to?"":", but not from the copy's target?");
    for(unsigned n=0;n<CHARACTERS;n++)shaped[n]=blank;
    say("word 1 of the character is %s",heard.locked==(uint32_t)&listener[1]?"what it reads":"something else");
    real_world=TRUE;begin();
    static uint32_t value[3][8+WORDS];for(unsigned halves=0;halves<3;halves++){
        draw(halves);run_check(&shaped[0]);
        for(answer=0;answer<8+(int)WORDS;answer++)if(answer<4||answer>=8)value[halves][answer]=answer_of(&shaped[0]);
        next();
    }
    int first=-1;for(int n=0;n<8+(int)WORDS;n++)if(!value[0][n]&&value[1][n]&&value[2][n]==2*value[1][n]&&value[2][n]<=256){
        static const char *const names[]={"eax","edx","ecx","a floating point number"};if(first<0)first=n;
        if(n<4)say("it answers %lu, %lu and %lu for nothing, half and all of the picture, in %s",(unsigned long)value[0][n],(unsigned long)value[1][n],(unsigned long)value[2][n],names[n]);
        else say("it answers %lu, %lu and %lu for nothing, half and all of the picture, in word %d of the character",(unsigned long)value[0][n],(unsigned long)value[1][n],(unsigned long)value[2][n],n-8);
    }
    say("left behind: eax %s %s %s, unit %lx %lx %lx, number %lu %lu %lu",kind(value[0][0]),kind(value[1][0]),kind(value[2][0]),(unsigned long)left_over[3],0ul,0ul,(unsigned long)value[0][3],(unsigned long)value[1][3],(unsigned long)value[2][3]);
    for(int n=8;n<8+(int)WORDS;n++)if(value[0][n]!=value[1][n]||value[1][n]!=value[2][n])say("  word %d of the character: %lu, %lu, %lu",n-8,(unsigned long)value[0][n],(unsigned long)value[1][n],(unsigned long)value[2][n]);
    say("%ld copies were waited for, checks %lu, own way %lu",fake_waits,(unsigned long)(publish(),shared[WAY_CHECKS]),(unsigned long)shared[WAY_EXACT]);
    if(first<0)return 6;
    answer=first;full=value[2][first];
    begin();waits_before=fake_waits;
    for(unsigned n=0;n<100;n++){for(unsigned c=0;c<8;c++)one_check(&known[c],now_visible(c),real_reader,TRUE);next();}
    say("the client's own way: %u checks, %u wrong, %ld waits",checked,wrong,fake_waits-waits_before);unsigned bad=wrong;waits_before=fake_waits;
    shared[OPTIONS]=1;next();begin();
    for(unsigned n=0;n<400;n++){for(unsigned c=0;c<CHARACTERS/2;c++)if((n+c)%4==0)one_check(&known[c+8],now_visible(c),real_reader,FALSE);next();}
    publish();
    say("with earlier pictures: %u checks, %u wrong, %ld waits, %u visible at first, %u looked at once more",checked,wrong,fake_waits-waits_before,told_visible,told_again);
    say("its receipt: checks %lu answered %lu first %lu own way %lu unknown %lu twice %lu lost %lu, misuse %ld",(unsigned long)shared[WAY_CHECKS],(unsigned long)shared[WAY_ANSWERED],(unsigned long)shared[WAY_FIRST],
        (unsigned long)shared[WAY_EXACT],(unsigned long)shared[WAY_NOBODY],(unsigned long)shared[WAY_TWICE],(unsigned long)shared[WAY_LOST],fake_misuse);
    bad+=wrong;for(unsigned n=0;n<named;n++)*variables[n]=before[n];
    ULONG left=close_device();say("%s, device left %lu",bad||fake_waits!=waits_before||shared[WAY_NOBODY]||left?"NOT GOOD":"GOOD",(unsigned long)left);
    return 0;
}
