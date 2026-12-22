// The game's water surfaces keep the filtering the game asks for, whatever MKW_ANISO says (vk_tex_slots.c make_sampler).
//
// Why: the water repeats one small wave normal map over the whole surface and counts on the console's 1x filtering to
// blur it away in the distance; at 16x every repeat stays sharp and the surface shows as a tiled pattern (#1314,
// Starview Peak). Its samplers cannot tell it apart: the material census of 1.0.0 (294 102 texture bindings) has the
// water's exact parameters on 17 981 other textures, cliffs and roads among them, which do want the setting. So the
// textures themselves are recognized by their first bytes as the game's files hold them, the same in 1.0.0, 1.8.0 and
// 1.9.0. A mod that replaces one gets the setting like any other texture.
#include "vk_tex_internal.h"
#include "cfg.h"

#define WATER_HASHED 16384u   // bytes of level 0: less than any of them holds in all

static const struct { uint64_t hash; uint16_t w; } water[] = {
    {0x9c66ebccd1679e92ull, 512},    // CmnTex_Special_Water_Nrm: the waves of every water surface
    {0xf5a41e4b32c185e1ull, 512},    // CmnTex_Special_Water_SBC1U
    {0x21166d2186574c8cull, 1024},   // CmnTex_Special_WaterFoam_BC4U
    {0xe79fd3f064e7939bull, 1024},   // CmnTex_Special_RainbowRiver_1_Mip_BC4U (Starview Peak)
    {0x469c5b0dc6ae789cull, 1024},   // CmnTex_Special_RainbowRiver_2_Mip_BC4U
    {0xac442c2c5b25e7a1ull, 256},    // CmnTex_Special_AuroraRiver_Emm (Starview Peak)
    {0x1182985f8b029a25ull, 256},    // CmnObj_WaterSurface000_FirstCircuit_Alb
    {0xc8b1c527611b4fc0ull, 512},    // CmnObj_WaterSurface000_LagoonCity_Alb
    {0x6b72fb07b0d0e1c4ull, 512},    // CmnObj_WaterSurface000_RaftingRiver_Alb
    {0x428393df3095faecull, 512},    // CmnObj_WaterSurface000_ShyGuyBazaar_Alb
    {0x10b4fbb72548c070ull, 1024},   // CmnObj_WaterSurface000_K_WaterDeep_Emm
};

float vk_tex_aniso_min(void) {
    static float v = -1;
    if (v < 0) v = (float)atof(cfg_value("MKW_ANISO"));   // "game": 0
    return v;
}

// 1 when t's storage holds one of the water textures and the setting would change its filtering.
int vk_tex_water(const tex_t *t) {
    const nvn_texdesc *d = &t->d;
    if (vk_tex_aniso_min() <= 1 || !t->mem || t->L.size < WATER_HASHED || d->width != d->height || d->levels < 2 ||
        (d->width != 256 && d->width != 512 && d->width != 1024))
        return 0;
    uint64_t h = vk_texpre_hash(t->mem, WATER_HASHED);
    for (size_t i = 0; i < sizeof water / sizeof *water; i++)
        if (water[i].hash == h && water[i].w == d->width) return 1;
    return 0;
}
