// The "profiles" page's drawing (profiles_view.cpp): the players of one install, which one plays next, a new one,
// rename and remove. It reads the list the glue (profiles.cpp) refreshes every frame and answers with what the
// player asked for; it calls nothing of the runtime, so a test can fill the list and rasterise it.
#ifndef MKW_UI_PROFILES_VIEW_H
#define MKW_UI_PROFILES_VIEW_H

#include <string>
#include <vector>

#include "pages.h"

namespace pages {

struct ProfileItem {
    std::string id;     // "" the first player, else the folder's number (core/base/players.h)
    std::string name;
    bool active = false;   // the one the next start plays
    bool pictures = false; // a profile or a Play picture of theirs is kept
};

struct ProfilesView {
    std::vector<ProfileItem> list;
    int max = 16;            // PLAYERS_MAX
    bool failed = false;     // the last write failed: said under the list
};

struct ProfilesOut {
    int pick = -1;               // the index to play as
    int rename = -1;             // the index renamed ...
    std::string rename_to;       // ... to this (as typed: the glue cleans it)
    bool create = false;         // a new profile ...
    std::string create_name;     // ... with this name
    int remove = -1;             // the index removed, confirmed
    int picture = -1;            // the index a picture is asked for ...
    bool play_picture = false;   // ... the Play tile's, else the profile's
    int no_pictures = -1;        // the index whose pictures are taken away
};

ProfilesOut profiles_view(kit::Ui &ui, ProfilesView &v, const PageRect &r);

}  // namespace pages

#endif
