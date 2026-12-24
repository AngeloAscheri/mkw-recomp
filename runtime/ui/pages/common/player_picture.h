#pragma once

#include "imgui.h"

namespace pages {

// The texture of the player's picture `which` ("avatar" or "play") of folder dir, and its size; 0 when there is none
// or it cannot be drawn.
ImTextureID player_picture_texture(const char *dir, const char *which, float *w, float *h);
void forget_player_pictures(); // a picture changed: they are read again

} // namespace pages
