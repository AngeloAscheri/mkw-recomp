// The player's pictures (players.h player_picture) as textures of the start screen's renderer: decoded once, the
// larger side brought down to 1024, a profile picture cut to its middle square (it is drawn round), and decoded again
// after forget_player_pictures (a new one was picked).
#include "player_picture.h"

#include <algorithm>
#include <cstdlib>
#include <cstring>
#include <map>
#include <string>
#include <vector>

#include "registry.h"
#include "shell_textures.h"
#include "../../../third_party/stb/stb_image.h" // the implementation is ui/launcher/mods_browse.cpp's

extern "C" {
#include "platform/platform.h"
#include "players.h"
}

namespace pages {

namespace {

struct Loaded {
    uint32_t handle = 0;
    float w = 0, h = 0;
};
std::map<std::string, Loaded> g_loaded; // by path; handle 0: not a picture, not tried again

Loaded load(const char *path, bool square) {
    Loaded out;
    uint64_t n = 0;
    uint8_t *data = plat_file_read(path, &n);
    int w = 0, h = 0, comp = 0;
    unsigned char *px = data ? stbi_load_from_memory(data, static_cast<int>(n), &w, &h, &comp, 4) : nullptr;
    free(data);
    if (!px) return out;
    const int cw = square ? std::min(w, h) : w, ch = square ? std::min(w, h) : h;
    const int x0 = (w - cw) / 2, y0 = (h - ch) / 2;
    const int step = (std::max(cw, ch) + 1023) / 1024, sw = std::max(cw / step, 1), sh = std::max(ch / step, 1);
    std::vector<unsigned char> small(static_cast<size_t>(sw) * static_cast<size_t>(sh) * 4);
    for (int y = 0; y < sh; y++)
        for (int x = 0; x < sw; x++)
            memcpy(&small[(static_cast<size_t>(y) * sw + x) * 4], px + (static_cast<size_t>(y0 + y * step) * w + x0 + x * step) * 4, 4);
    const UiTextures *t = ui_reg_textures();
    if (t->create) out.handle = t->create(sw, sh, small.data(), sw * 4, 0);
    out.w = static_cast<float>(sw), out.h = static_cast<float>(sh);
    stbi_image_free(px);
    return out;
}

} // namespace

ImTextureID player_picture_texture(const char *dir, const char *which, float *w, float *h) {
    char path[PLAT_PATH_MAX * 2 + 16];
    if (!player_picture(dir, which, path, sizeof path)) return 0;
    auto it = g_loaded.find(path);
    if (it == g_loaded.end()) it = g_loaded.emplace(path, load(path, strcmp(which, "avatar") == 0)).first;
    if (!it->second.handle) return 0;
    *w = it->second.w, *h = it->second.h;
    return shell::TextureOf(it->second.handle);
}

void forget_player_pictures() {
    const UiTextures *t = ui_reg_textures();
    for (const auto &p : g_loaded)
        if (p.second.handle && t->destroy) t->destroy(p.second.handle);
    g_loaded.clear();
}

} // namespace pages
