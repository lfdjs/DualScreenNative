/* DualScreenNative original graphics, input and audio diagnostic. MIT. */
#include <3ds.h>
#include <citro2d.h>
#include <citro3d.h>
#include <stdio.h>
#include <string.h>
#include <math.h>
#include "cube_shbin.h"

#define TRANSFER_FLAGS (GX_TRANSFER_FLIP_VERT(0) | GX_TRANSFER_OUT_TILED(0) | \
 GX_TRANSFER_RAW_COPY(0) | GX_TRANSFER_IN_FORMAT(GX_TRANSFER_FMT_RGBA8) | \
 GX_TRANSFER_OUT_FORMAT(GX_TRANSFER_FMT_RGB8) | GX_TRANSFER_SCALING(GX_TRANSFER_SCALE_NO))
#define COL(r,g,b) C2D_Color32(r,g,b,255)
#define SAMPLES 2205

typedef struct { float x,y,z,r,g,b,a; } Vertex;
static Vertex *vertices;
static DVLB_s *shader;
static shaderProgram_s program;
static C3D_AttrInfo attrs;
static C3D_BufInfo buffers;
static int transform;
static s16 *audio;
static ndspWaveBuf wave;
static bool sound_ready;

static void log_line(const char *message) {
    svcOutputDebugString(message, strlen(message));
}

/* A tiny locally generated bitmap alphabet avoids shared-font dependencies. */
static const unsigned char glyphs[36][7] = {
 {14,17,19,21,25,17,14},{4,12,4,4,4,4,14},{14,17,1,2,4,8,31},
 {30,1,1,14,1,1,30},{2,6,10,18,31,2,2},{31,16,16,30,1,1,30},
 {14,16,16,30,17,17,14},{31,1,2,4,8,8,8},{14,17,17,14,17,17,14},
 {14,17,17,15,1,1,14},
 {14,17,17,31,17,17,17},{30,17,17,30,17,17,30},{14,17,16,16,16,17,14},
 {30,17,17,17,17,17,30},{31,16,16,30,16,16,31},{31,16,16,30,16,16,16},
 {14,17,16,23,17,17,15},{17,17,17,31,17,17,17},{14,4,4,4,4,4,14},
 {7,2,2,2,18,18,12},{17,18,20,24,20,18,17},{16,16,16,16,16,16,31},
 {17,27,21,21,17,17,17},{17,25,21,19,17,17,17},{14,17,17,17,17,17,14},
 {30,17,17,30,16,16,16},{14,17,17,17,21,18,13},{30,17,17,30,20,18,17},
 {15,16,16,14,1,1,30},{31,4,4,4,4,4,4},{17,17,17,17,17,17,14},
 {17,17,17,17,17,10,4},{17,17,17,21,21,27,17},{17,17,10,4,10,17,17},
 {17,17,10,4,4,4,4},{31,1,2,4,8,16,31}
};
static void label(float x,float y, float scale, const char *s,u32 color) {
    for (;*s;s++, x+=6*scale) {
        int id = *s>='0' && *s<='9' ? *s-'0' :
                 *s>='A' && *s<='Z' ? *s-'A'+10 : -1;
        for(int row=0;row<7;row++) {
            unsigned bits = id>=0 ? glyphs[id][row] :
                (*s==':' && (row==2||row==5)) || (*s=='.' && row==6) ? 4 :
                *s=='-' && row==3 ? 14 : 0;
            // Merge contiguous pixels, reducing draw-call and vertex pressure.
            for(int i=0;i<5;) {
                if (!(bits & (16>>i))) { i++; continue; }
                int first=i;
                while(i<5 && (bits & (16>>i))) i++;
                C2D_DrawRectSolid(x+first*scale,y+row*scale,0.5f,
                                  (i-first)*scale,scale,color);
            }
        }
    }
}

static bool prepare_cube(void) {
    const float corners[8][3] = {
        {-1,-1,-1},{1,-1,-1},{1,1,-1},{-1,1,-1},
        {-1,-1,1},{1,-1,1},{1,1,1},{-1,1,1}
    };
    const unsigned faces[6][4] = {
        {0,1,2,3},{5,4,7,6},{4,0,3,7},{1,5,6,2},{3,2,6,7},{4,5,1,0}
    };
    const float palette[6][3] = {
        {0.13f,0.74f,0.85f},{0.20f,0.39f,0.95f},{0.99f,0.54f,0.23f},
        {0.96f,0.80f,0.28f},{0.34f,0.89f,0.53f},{0.64f,0.40f,0.94f}
    };
    const int tri[6]={0,1,2,0,2,3};
    vertices = linearAlloc(36*sizeof(Vertex));
    if(!vertices) return false;
    shader = DVLB_ParseFile((u32*)cube_shbin, cube_shbin_size);
    if(!shader) return false;
    shaderProgramInit(&program);
    shaderProgramSetVsh(&program,&shader->DVLE[0]);
    transform=shaderInstanceGetUniformLocation(program.vertexShader,"transform");
    if(transform<0) return false;
    for(int f=0;f<6;f++) for(int i=0;i<6;i++) {
        const float *p=corners[faces[f][tri[i]]], *c=palette[f];
        vertices[f*6+i]=(Vertex){p[0],p[1],p[2],c[0],c[1],c[2],1.0f};
    }
    GSPGPU_FlushDataCache(vertices,36*sizeof(Vertex));
    AttrInfo_Init(&attrs);
    AttrInfo_AddLoader(&attrs,0,GPU_FLOAT,3);
    AttrInfo_AddLoader(&attrs,1,GPU_FLOAT,4);
    BufInfo_Init(&buffers);
    BufInfo_Add(&buffers,vertices,sizeof(Vertex),2,0x10);
    return true;
}

static void draw_cube(float ax,float ay,float distance) {
    C3D_Mtx projection,model,mvp;
    Mtx_PerspTilt(&projection,C3D_AngleFromDegrees(52),C3D_AspectRatioTop,0.1f,50.0f,false);
    Mtx_Identity(&model);
    Mtx_Translate(&model,0,0,-distance,true);
    Mtx_RotateX(&model,ax,true);
    Mtx_RotateY(&model,ay,true);
    Mtx_Multiply(&mvp,&projection,&model);
    C3D_BindProgram(&program);
    C3D_SetAttrInfo(&attrs);
    C3D_SetBufInfo(&buffers);
    C3D_DepthTest(true,GPU_GEQUAL,GPU_WRITE_ALL);
    C3D_CullFace(GPU_CULL_NONE);
    for(int i=0;i<6;i++) C3D_TexEnvInit(C3D_GetTexEnv(i));
    C3D_TexEnvSrc(C3D_GetTexEnv(0),C3D_Both,GPU_PRIMARY_COLOR,0,0);
    C3D_TexEnvFunc(C3D_GetTexEnv(0),C3D_Both,GPU_REPLACE);
    C3D_FVUnifMtx4x4(GPU_VERTEX_SHADER,transform,&mvp);
    C3D_DrawArrays(GPU_TRIANGLES,0,36);
}

static bool init_audio(void) {
    if(R_FAILED(ndspInit())) return false;
    audio=linearAlloc(SAMPLES*sizeof(s16));
    if(!audio) { ndspExit(); return false; }
    // Short, decaying diagnostic noise pulse; no music or external samples.
    u32 seed=731;
    for(unsigned i=0;i<SAMPLES;i++) {
        seed=seed*1664525u+1013904223u;
        int sample=(int)((seed>>16)&65535)-32768;
        audio[i]=(s16)(sample*(int)(SAMPLES-i)/(int)(SAMPLES*4));
    }
    DSP_FlushDataCache(audio,SAMPLES*sizeof(s16));
    ndspSetOutputMode(NDSP_OUTPUT_STEREO);
    ndspChnReset(0);
    ndspChnSetInterp(0,NDSP_INTERP_LINEAR);
    ndspChnSetRate(0,22050);
    ndspChnSetFormat(0,NDSP_FORMAT_MONO_PCM16);
    float mix[12]={1.0f,1.0f};
    ndspChnSetMix(0,mix);
    memset(&wave,0,sizeof(wave));
    wave.data_vaddr=audio;
    wave.nsamples=SAMPLES;
    return true;
}
static bool beep(void) {
    if(!sound_ready || (wave.status!=NDSP_WBUF_FREE && wave.status!=NDSP_WBUF_DONE))
        return false;
    ndspChnWaveBufAdd(0,&wave);
    return true;
}

int main(void) {
    gfxInitDefault();
    if(!C3D_Init(C3D_DEFAULT_CMDBUF_SIZE)) { gfxExit(); return 1; }
    if(!C2D_Init(8192)) { C3D_Fini(); gfxExit(); return 1; }
    C3D_RenderTarget *top=C3D_RenderTargetCreate(240,400,GPU_RB_RGBA8,GPU_RB_DEPTH24_STENCIL8);
    C3D_RenderTarget *bottom=C2D_CreateScreenTarget(GFX_BOTTOM,GFX_LEFT);
    if(!top || !bottom || !prepare_cube()) {
        log_line("DSN_PROBE INIT_FAILED\n");
        if(shader) { shaderProgramFree(&program); DVLB_Free(shader); }
        if(vertices) linearFree(vertices);
        C2D_Fini(); C3D_Fini(); gfxExit(); return 2;
    }
    C3D_RenderTargetSetOutput(top,GFX_TOP,GFX_LEFT,TRANSFER_FLAGS);
    sound_ready=init_audio();
    log_line(sound_ready ? "DSN_PROBE START audio=1\n" : "DSN_PROBE START audio=0\n");
    u64 frames=0,start=osGetTime(), last=start, interval_frames=0;
    unsigned fps10=0, presses=0,touches=0,beeps=0;
    float ax=0.4f,ay=0.6f,distance=5.0f;
    bool spin=true;
    touchPosition touch={160,120};
    while(aptMainLoop()) {
        hidScanInput();
        u32 down=hidKeysDown(), held=hidKeysHeld();
        if(down&KEY_START) break;
        if(down) presses++;
        if(down&KEY_X) spin=!spin;
        if(down&KEY_B) { ax=0.4f;ay=0.6f;distance=5; }
        if(down&KEY_A) { if(beep()) beeps++; }
        if(down&KEY_TOUCH) { touches++; if(beep()) beeps++; }
        if(held&KEY_TOUCH) hidTouchRead(&touch);
        circlePosition pad;
        hidCircleRead(&pad);
        if(spin) { ax+=0.011f; ay+=0.017f; }
        ax+=(float)pad.dy/4000.0f;
        ay+=(float)pad.dx/4000.0f;
        if(held&KEY_LEFT) ay-=0.045f;
        if(held&KEY_RIGHT) ay+=0.045f;
        if(held&KEY_UP) ax+=0.045f;
        if(held&KEY_DOWN) ax-=0.045f;
        if(held&KEY_L) distance=fminf(8.0f,distance+0.04f);
        if(held&KEY_R) distance=fmaxf(3.0f,distance-0.04f);
        if(!C3D_FrameBegin(C3D_FRAME_SYNCDRAW)) continue;
        C3D_RenderTargetClear(top,C3D_CLEAR_ALL,0x111B2BFF,0);
        C3D_FrameDrawOn(top);
        draw_cube(ax,ay,distance);
        C2D_Prepare();
        C2D_TargetClear(bottom,COL(16,24,39));
        C2D_SceneBegin(bottom);
        char buf[80];
        const u32 white=COL(232,241,250), cyan=COL(68,221,230);
        C2D_DrawRectSolid(0,0,0,320,35,COL(33,57,86));
        label(12,10,2,"DSN 3DS PROBE",cyan);
        snprintf(buf,sizeof(buf),"FPS %u.%u  FRAME %llu",fps10/10,fps10%10,(unsigned long long)frames);
        label(12,45,2,buf,white);
        snprintf(buf,sizeof(buf),"INPUT %u  TOUCH %u",presses,touches);
        label(12,65,2,buf,white);
        snprintf(buf,sizeof(buf),"AUDIO %s  BEEPS %u",sound_ready?"ON":"OFF",beeps);
        label(12,85,2,buf,white);
        C2D_DrawRectSolid(12,108,0,296,66,COL(27,47,69));
        C2D_DrawRectSolid(16+touch.px*284.0f/320.0f,112+touch.py*54.0f/240.0f,0.25f,5,5,cyan);
        label(22,124,1,"TOUCH TO TEST",white);
        label(12,183,1,"A SOUND   B RESET   X SPIN   L R ZOOM",white);
        label(12,200,1,"START EXIT   PAD ROTATE",white);
        label(12,218,1,"NATIVE COUNTERS: HOST LOG",cyan);
        C2D_Flush();
        C3D_FrameEnd(0);
        frames++; interval_frames++;
        u64 now=osGetTime();
        if(now-last>=1000) {
            fps10=(unsigned)(interval_frames*10000/(now-last));
            snprintf(buf,sizeof(buf),"DSN_PROBE FPS10=%u frames=%llu input=%u touch=%u audio=%u\n",
                     fps10,(unsigned long long)frames,presses,touches,beeps);
            log_line(buf);
            interval_frames=0; last=now;
        }
    }
    char final[100];
    snprintf(final,sizeof(final),"DSN_PROBE EXIT frames=%llu elapsed_ms=%llu input=%u touch=%u audio=%u\n",
             (unsigned long long)frames,(unsigned long long)(osGetTime()-start),presses,touches,beeps);
    log_line(final);
    if(sound_ready) { ndspChnWaveBufClear(0); ndspExit(); linearFree(audio); }
    shaderProgramFree(&program); DVLB_Free(shader); linearFree(vertices);
    C2D_Fini(); C3D_Fini(); gfxExit();
    return 0;
}
